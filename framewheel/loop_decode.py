import json
import shutil
import subprocess
import time
import uuid
from pathlib import Path

from framewheel.montage import assemble


def _frames(path):
    command = ['ffmpeg', '-v', 'error', '-i', str(path), '-vf', 'scale=32:32:flags=area,gblur=sigma=0.7,format=gray', '-f', 'rawvideo', '-']
    data = subprocess.run(command, capture_output=True, check=True).stdout
    return [data[i:i + 1024] for i in range(0, len(data), 1024)]


def _score(a, b, x, y):
    return sum(abs(left - right) for k in range(-4, 5) for left, right in zip(a[x + k], b[y + k]))


def decode_loop(project, generator):
    with project.lock:
        ids = project.data['columns']
        if len(ids) < 2 or not ids[0] or not ids[-1]:
            raise ValueError('A loop requires a first and last clip.')
        first = project.selected_result(project.variant(ids[0]))
        last = project.selected_result(project.variant(ids[-1]))
        if not first or not last:
            raise ValueError('Select completed first and last clips.')
        right = last.get('right_source')
        if not right or right.get('variant_id') != ids[0] or right.get('result_id') != first['id'] or right.get('start', 0) + right.get('length', 0) != 4:
            raise ValueError('Generate the last clip using the selected first clip as its right latent.')
        if (first['width'], first['height'], first['fps']) != (last['width'], last['height'], last['fps']):
            raise ValueError('First and last clips must have matching dimensions and frame rate.')
        first_latent = project.file(first['latent'])
        last_latent = project.file(last['latent'])
        if not first_latent.is_file() or not last_latent.is_file():
            raise ValueError('The selected latent file is missing.')
        fps = first['fps']
        if first['duration'] * fps // 8 + 1 <= 4 or last['duration'] * fps // 8 + 1 < 6:
            raise ValueError('The selected clips are too short for loop decoding.')

    original = assemble(project)
    identifier = uuid.uuid4().hex
    input_dir = generator.comfy_path / 'input'
    first_name = 'framewheel_loop_' + identifier + '_first.latent'
    last_name = 'framewheel_loop_' + identifier + '_last.latent'
    shutil.copyfile(first_latent, input_dir / first_name)
    shutil.copyfile(last_latent, input_dir / last_name)
    vae = generator.templates['both']['251:229']['inputs']['vae_name']
    def node(kind, **inputs):
        return {'class_type': kind, 'inputs': inputs}
    graph = {
        '1': node('LoadLatent', latent=last_name),
        '2': node('LoadLatent', latent=first_name),
        '3': node('LatentCut', samples=['1', 0], dim='t', index=-6, amount=6),
        '4': node('LatentCut', samples=['2', 0], dim='t', index=4, amount=6),
        '5': node('LatentConcat', samples1=['3', 0], samples2=['4', 0], dim='t'),
        '6': node('VAELoader', vae_name=vae),
        '7': node('VAEDecodeTiled', samples=['5', 0], vae=['6', 0], tile_size=512, overlap=64, temporal_size=64, temporal_overlap=16),
        '8': node('CreateVideo', images=['7', 0], fps=fps),
        '9': node('SaveVideo', video=['8', 0], filename_prefix='framewheel/' + identifier + '_loop_context', format='auto', **{'format.codec': 'auto', 'codec': 'auto'}),
    }
    prompt_id = generator._json('/prompt', {'prompt': graph, 'client_id': identifier})['prompt_id']
    while True:
        history = generator._json('/history/' + prompt_id)
        if prompt_id in history:
            item = history[prompt_id]
            if item.get('status', {}).get('status_str') != 'success':
                raise RuntimeError('Loop decoding failed: ' + json.dumps(item.get('status', {}).get('messages', [])))
            break
        time.sleep(2)
    entry = item['outputs']['9']['images'][0]
    base = (generator.comfy_path / entry.get('type', 'output')).resolve()
    patch = (base / entry.get('subfolder', '') / entry['filename']).resolve()
    if not patch.is_relative_to(base):
        raise RuntimeError('Invalid ComfyUI output path.')

    full_frames, patch_frames = _frames(original), _frames(patch)
    if len(full_frames) < 160 or len(patch_frames) < 80:
        raise ValueError('The clips are too short to align the loop.')
    # Compare corresponding nine-frame windows around each candidate boundary.
    left = min((_score(full_frames, patch_frames, x, y), x, y)
               for x in range(len(full_frames) - 72, len(full_frames) - 12)
               for y in range(4, min(27, len(patch_frames) - 4)))
    right = min((_score(full_frames, patch_frames, x, y), x, y)
                for x in range(4, min(72, len(full_frames) - 4))
                for y in range(52, len(patch_frames) - 4))
    _, lx, ly = left
    _, rx, ry = right
    if ly + 4 >= ry - 4:
        raise ValueError('The decoded loop overlap is too short to align.')
    body_start, body_end = rx + 4, lx - 4
    if body_start >= body_end:
        raise ValueError('Could not align the loop boundaries.')
    output = project.path / 'exports' / ('loop_context_' + identifier[:12] + '.mp4')
    duration = (body_end - body_start + ry - ly + 8) / fps
    graph = (
        f'[0:v]split=3[bodyin][startin][endin];[1:v]split=3[patchstart][patchmid][patchend];'
        f'[bodyin]trim=start_frame={body_start}:end_frame={body_end},setpts=PTS-STARTPTS[body];'
        f'[startin]trim=start_frame={lx-4}:end_frame={lx+4},setpts=PTS-STARTPTS[sa];'
        f'[patchstart]trim=start_frame={ly-4}:end_frame={ly+4},setpts=PTS-STARTPTS[sb];'
        f"[sa][sb]blend=all_expr='A*(1-N/7)+B*N/7'[start];"
        f'[patchmid]trim=start_frame={ly+4}:end_frame={ry-4},setpts=PTS-STARTPTS[mid];'
        f'[patchend]trim=start_frame={ry-4}:end_frame={ry+4},setpts=PTS-STARTPTS[ea];'
        f'[endin]trim=start_frame={rx-4}:end_frame={rx+4},setpts=PTS-STARTPTS[eb];'
        f"[ea][eb]blend=all_expr='A*(1-N/7)+B*N/7'[end];"
        f'[body][start][mid][end]concat=n=4:v=1:a=0[v];'
        f'[0:a]asplit=2[at][ah];'
        f'[at]atrim=start={body_start/fps:.9f},asetpts=PTS-STARTPTS[tail];'
        f'[ah]atrim=end={body_start/fps:.9f},asetpts=PTS-STARTPTS[head];'
        f'[tail][head]concat=n=2:v=0:a=1,apad,atrim=duration={duration:.9f}[a]'
    )
    command = ['ffmpeg', '-v', 'error', '-nostdin', '-filter_complex_threads', '1', '-i', str(original), '-i', str(patch), '-filter_complex', graph, '-map', '[v]', '-map', '[a]', '-c:v', 'libx264', '-preset', 'fast', '-crf', '18', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', '-n', str(output)]
    subprocess.run(command, capture_output=True, text=True, check=True)
    return output
