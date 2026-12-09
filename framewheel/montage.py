import json
import subprocess
import uuid

FILTERS = {
    'none': 'null',
    'film': 'curves=preset=vintage,noise=alls=6:allf=t',
    'mono': 'hue=s=0',
    'warm': 'colorbalance=rs=.08:bs=-.04',
    'cool': 'colorbalance=rs=-.04:bs=.08',
    'vivid': 'eq=saturation=1.35:contrast=1.05',
}


def video_frame_count(path):
    command = ['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_entries', 'stream=nb_frames', '-of', 'json', str(path)]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    streams = json.loads(result.stdout)['streams']
    if streams and streams[0].get('nb_frames', '').isdigit():
        return int(streams[0]['nb_frames'])
    command[1:1] = ['-count_frames']
    command[command.index('stream=nb_frames')] = 'stream=nb_read_frames'
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    return int(json.loads(result.stdout)['streams'][0]['nb_read_frames'])


def assemble(project):
    with project.lock:
        project.require()
        entries = []
        effect = project.data['settings'].get('filter', 'none')
        if effect not in FILTERS: raise ValueError('Unknown filter.')
        previous = None
        for ident in project.data['columns']:
            if ident is None:
                raise ValueError('The timeline contains an empty column.')
            v = project.variant(ident)
            result = project.selected_result(v)
            if result is None:
                raise ValueError(f"{v['name']}: select a completed generation.")
            path = project.file(result['video'])
            if not path.is_file():
                raise ValueError(f'Video file not found: {path.name}')
            trim = 0
            if previous and result.get('source') == {'variant_id': previous[0], 'result_id': previous[1]['id']}:
                trim = (result.get('overlap', 0) - 1) * 8 + 1 if result.get('overlap') else 0
            elif previous:
                right = previous[1].get('right_source')
                if right and right.get('variant_id') == ident and right.get('result_id') == result['id'] and right.get('start') == 1 and right.get('length') == 3:
                    trim = 25
            entries.append((path, trim, result))
            previous = ident, result
        if not entries:
            raise ValueError('The timeline is empty.')
        first = entries[0][2]
        loop_overlap = 0
        last = entries[-1][2]
        if len(entries) > 1 and last['end_hash'] == first['start_hash']:
            first_id = project.data['columns'][0]
            last_id = project.data['columns'][-1]
            loop_overlap = 0
            if first.get('source') == {'variant_id': last_id, 'result_id': last['id']} and first.get('overlap'):
                loop_overlap = (first['overlap'] - 1) * 8 + 1
            right = last.get('right_source')
            if not loop_overlap and right and right.get('variant_id') == first_id and right.get('result_id') == first['id'] and right.get('length') in (1, 2, 3) and right.get('start') + right.get('length') == 4:
                loop_overlap = 23
            if loop_overlap:
                path, _, result = entries[0]
                entries[0] = (path, loop_overlap, result)
        if any((e[2]['width'], e[2]['height'], e[2]['fps']) != (first['width'], first['height'], first['fps']) for e in entries):
            raise ValueError('All clips must have the same resolution and frame rate.')
        output_dir = project.path / 'exports'
        output_dir.mkdir(parents=True, exist_ok=True)
        output = output_dir / ('framewheel_' + uuid.uuid4().hex[:12] + '.mp4')

    fps = first['fps']
    lengths = [video_frame_count(entry[0]) for entry in entries]
    cmd = ['ffmpeg', '-v', 'error', '-nostdin', '-filter_complex_threads', '1']
    for path, _, _ in entries:
        cmd += ['-i', str(path)]
    filters = []
    accumulated = 0
    for i, (_, overlap, _) in enumerate(entries):
        if overlap >= lengths[i]:
            raise ValueError('The overlap covers the entire next clip; no new frames remain.')
        fade = min(4, overlap, accumulated, lengths[i] - overlap) if i else 0
        trim = overlap - fade
        length = lengths[i] - trim
        filters.append(f'[{i}:v]trim=start_frame={trim},setpts=PTS-STARTPTS,settb=AVTB[v{i}]')
        filters.append(f'[{i}:a]atrim=start={trim / fps:.9f}:end={lengths[i] / fps:.9f},asetpts=PTS-STARTPTS,apad=whole_dur={length / fps:.9f}[a{i}]')
        if i == 0:
            video, audio = 'v0', 'a0'
            accumulated = length
            continue
        if fade:
            offset = (accumulated - fade) / fps
            filters.append(f'[{video}][v{i}]xfade=transition=fade:duration={fade / fps:.9f}:offset={offset:.9f}[xv{i}]')
            filters.append(f'[{audio}][a{i}]acrossfade=d={fade / fps:.9f}[xa{i}]')
            accumulated += length - fade
        else:
            filters.append(f'[{video}][{audio}][v{i}][a{i}]concat=n=2:v=1:a=1[xv{i}][xa{i}]')
            accumulated += length
        video, audio = f'xv{i}', f'xa{i}'
    if loop_overlap:
        fade = 4
        if accumulated <= fade * 2:
            raise ValueError('The video is too short to smooth the loop seam.')
        end = (accumulated - fade) / fps
        duration = fade / fps
        filters += [
            f'[{video}]split=3[loop_vtail][loop_vhead][loop_vmid]',
            f'[loop_vtail]trim=start_frame={accumulated - fade}:end_frame={accumulated},setpts=PTS-STARTPTS,settb=AVTB[loop_tail]',
            f'[loop_vhead]trim=end_frame={fade},setpts=PTS-STARTPTS,settb=AVTB[loop_head]',
            f'[loop_tail][loop_head]xfade=transition=fade:duration={duration:.9f}:offset=0,trim=end_frame={fade},setpts=PTS-STARTPTS[loop_blend]',
            f'[loop_vmid]trim=start_frame={fade}:end_frame={accumulated - fade},setpts=PTS-STARTPTS[loop_mid]',
            '[loop_blend][loop_mid]concat=n=2:v=1:a=0[loop_video]',
            f'[{audio}]asplit=3[loop_atail][loop_ahead][loop_amid]',
            f'[loop_atail]atrim=start={end:.9f}:end={accumulated / fps:.9f},asetpts=PTS-STARTPTS[loop_tail_audio]',
            f'[loop_ahead]atrim=end={duration:.9f},asetpts=PTS-STARTPTS[loop_head_audio]',
            f'[loop_tail_audio][loop_head_audio]acrossfade=d={duration:.9f}[loop_blend_audio]',
            f'[loop_amid]atrim=start={duration:.9f}:end={end:.9f},asetpts=PTS-STARTPTS[loop_mid_audio]',
            '[loop_blend_audio][loop_mid_audio]concat=n=2:v=0:a=1[loop_audio]',
        ]
        video, audio = 'loop_video', 'loop_audio'
    filters.append(f'[{video}]{FILTERS[effect]}[filtered_video]')
    video = 'filtered_video'
    cmd += ['-filter_complex', ';'.join(filters), '-map', f'[{video}]', '-map', f'[{audio}]', '-c:v', 'libx264', '-preset', 'fast', '-crf', '18', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', '-n', str(output)]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode:
        output.unlink(missing_ok=True)
        raise RuntimeError('Could not assemble video: ' + proc.stderr[-2500:])
    return output
