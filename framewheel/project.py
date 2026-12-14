import copy
import hashlib
import json
import os
import re
import shutil
import threading
import time
import uuid
from pathlib import Path

from framewheel.generator import GenerationRequest
from framewheel.loop_decode import decode_loop

DEFAULT_PROMPT = 'A smooth cinematic transition from the first image to the second, natural motion and consistent lighting.'
IMAGE_TYPES = {'.png', '.jpg', '.jpeg', '.webp', '.bmp'}


def digest(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


class Project:
    def __init__(self):
        self.path = None
        self.data = None
        self.lock = threading.RLock()
        self.job = {'running': False, 'message': '', 'error': None}

    def _save(self):
        temp = self.path / 'project.json.tmp'
        temp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(temp, self.path / 'project.json')

    def create(self, path):
        with self.lock:
            self._idle()
            directory = Path(path).expanduser().resolve()
            directory.mkdir(parents=True, exist_ok=True)
            if (directory / 'project.json').exists():
                raise ValueError('A project already exists in this folder. Open it or choose another folder.')
            self.path = directory
            self.data = {'version': 1, 'name': directory.name, 'settings': {'comfy_url': 'http://127.0.0.1:8188', 'comfy_path': '', 'folder': '', 'default_prompt': DEFAULT_PROMPT, 'width': 768, 'height': 512, 'fps': 24, 'filter': 'none'}, 'variants': [], 'columns': []}
            self._save()

    def open(self, path):
        with self.lock:
            self._idle()
            directory = Path(path).expanduser().resolve()
            data = json.loads((directory / 'project.json').read_text(encoding='utf-8'))
            if data.get('version') != 1 or not isinstance(data.get('variants'), list) or not isinstance(data.get('columns'), list):
                raise ValueError('Unsupported project file.')
            self.path, self.data = directory, data

    def _idle(self):
        if self.job['running']:
            raise ValueError('Wait for the current task to finish.')

    def require(self):
        if self.data is None:
            raise ValueError('Create or open a project first.')

    def state(self):
        with self.lock:
            return {'path': str(self.path) if self.path else None, 'project': copy.deepcopy(self.data), 'job': copy.deepcopy(self.job)}

    def variant(self, ident):
        for variant in self.data['variants']:
            if variant['id'] == ident:
                return variant
        raise ValueError('Variant not found.')

    def _asset(self, v, value):
        if not value:
            return ''
        source = Path(value).expanduser()
        if not source.is_absolute():
            source = self.file(str(source))
        if not source.is_file() or source.suffix.lower() not in IMAGE_TYPES:
            raise ValueError('Image not found or unsupported format.')
        target = self.path / 'variants' / v['id'] / 'images' / (digest(source) + source.suffix.lower())
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.copyfile(source, target)
        return str(target.relative_to(self.path))

    def _new_variant(self, start='', end='', prompt=None):
        ident = uuid.uuid4().hex
        (self.path / 'variants' / ident).mkdir(parents=True)
        v = {'id': ident, 'name': f"Variant {len(self.data['variants']) + 1}", 'start': start, 'end': end, 'start_name': Path(start).name if start else '', 'end_name': Path(end).name if end else '', 'prompt': prompt or self.data['settings']['default_prompt'], 'duration': 5, 'selected_for_generation': False, 'use_left_latent': True, 'use_right_latent': False, 'latent_elements': 1, 'skip_image_if_latent': True, 'results': [], 'selected_result': None}
        self.data['variants'].append(v)
        v['start'] = self._asset(v, start)
        v['end'] = self._asset(v, end)
        return v

    def import_folder(self, folder):
        with self.lock:
            self.require(); self._idle()
            directory = Path(folder).expanduser().resolve()
            pictures = sorted((p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_TYPES), key=lambda x: [int(part) if part.isdigit() else part.casefold() for part in re.split(r'(\d+)', x.name)])
            if len(pictures) < 2:
                raise ValueError('The folder must contain at least two images.')
            self.data['settings']['folder'] = str(directory)
            for first, last in zip(pictures, pictures[1:]):
                text = first.with_suffix('.txt')
                prompt = text.read_text(encoding='utf-8').strip() if text.is_file() else None
                v = self._new_variant(str(first), str(last), prompt)
                self.data['columns'].append(v['id'])
            self._save()

    def update_settings(self, data):
        with self.lock:
            self.require(); self._idle()
            settings = self.data['settings'].copy()
            for key in ('comfy_url', 'comfy_path', 'folder', 'default_prompt'):
                if key in data: settings[key] = str(data[key])
            for key in ('width', 'height', 'fps'):
                if key in data:
                    n = int(data[key])
                    if n < 1: raise ValueError(f'{key}: value must be positive.')
                    settings[key] = n
            if 'filter' in data:
                if data['filter'] not in ('none','film','mono','warm','cool','vivid'): raise ValueError('Unknown filter.')
                settings['filter'] = data['filter']
            self.data['settings'] = settings
            self._save()

    def add_variant(self, source=None):
        with self.lock:
            self.require(); self._idle()
            v = self._new_variant()
            if source:
                other = self.variant(source)
                for key in ('prompt','duration','use_left_latent','use_right_latent','latent_elements','skip_image_if_latent'):
                    if key in other: v[key] = other[key]
                v['start'] = self._asset(v, other['start'])
                v['end'] = self._asset(v, other['end'])
                v['start_name'] = other.get('start_name', '')
                v['end_name'] = other.get('end_name', '')
            self._save()
            return v

    def update_variant(self, ident, data):
        with self.lock:
            self.require(); self._idle()
            v = copy.deepcopy(self.variant(ident))
            for key in ('name','prompt'):
                if key in data: v[key] = str(data[key])
            for key in ('start','end'):
                if key in data:
                    v[key] = self._asset(v, str(data[key]))
                    v[key + '_name'] = str(data.get(key + '_name', Path(str(data[key])).name))
            if 'duration' in data:
                n = int(data['duration'])
                if n < 1: raise ValueError('Duration must be at least one second.')
                v['duration'] = n
            if 'selected_for_generation' in data: v['selected_for_generation'] = bool(data['selected_for_generation'])
            for key in ('use_left_latent', 'use_right_latent', 'skip_image_if_latent'):
                if key in data: v[key] = bool(data[key])
            if 'latent_elements' in data:
                count = int(data['latent_elements'])
                if count < 1: raise ValueError('The number of latent elements must be positive.')
                v['latent_elements'] = count
            if 'selected_result' in data:
                r = data['selected_result']
                if r is not None and not any(x['id'] == r for x in v['results']): raise ValueError('Result not found.')
                v['selected_result'] = r
            variants = self.data['variants']
            variants[next(i for i, current in enumerate(variants) if current['id'] == ident)] = v
            self._save()

    def delete_variant(self, ident):
        with self.lock:
            self.require(); self._idle()
            self.variant(ident)
            self.data['variants'] = [v for v in self.data['variants'] if v['id'] != ident]
            self.data['columns'] = [None if c == ident else c for c in self.data['columns']]
            self._save()

    def columns(self, action, index, variant=None):
        with self.lock:
            self.require(); self._idle()
            cols = self.data['columns']; index = int(index)
            if action == 'insert':
                if index < 0 or index > len(cols): raise ValueError('Invalid column number.')
                cols.insert(index, None)
            elif action == 'delete':
                if not 0 <= index < len(cols): raise ValueError('Invalid column number.')
                cols.pop(index)
            elif action == 'choose':
                if not 0 <= index < len(cols): raise ValueError('Invalid column number.')
                if variant is not None: self.variant(variant)
                cols[index] = variant
            else: raise ValueError('Unknown action.')
            self._save()

    def selected_result(self, v):
        return next((r for r in v['results'] if r['id'] == v.get('selected_result')), None)

    def file(self, relative):
        result = (self.path / relative).resolve()
        if not result.is_relative_to(self.path.resolve()): raise ValueError('Invalid project file path.')
        return result

    def start_generation(self, generator, column=None, variant_id=None):
        with self.lock:
            self.require(); self._idle()
            if column is None:
                if not any(self.variant(c)['selected_for_generation'] for c in self.data['columns'] if c):
                    raise ValueError('Select variants for generation and place them on the timeline.')
            else:
                column = int(column)
                if not 0 <= column < len(self.data['columns']): raise ValueError('Column not found.')
                self.variant(variant_id)
            self.job = {'running': True, 'message': 'Checking ComfyUI', 'error': None}
            threading.Thread(target=self._generate, args=(generator, column, variant_id), daemon=True).start()

    def _generate(self, generator, column=None, variant_id=None):
        try:
            generator.check()
            for index in range(len(self.data['columns'])):
                with self.lock:
                    if column is not None and index != column: continue
                    ident = variant_id if column is not None else self.data['columns'][index]
                    if ident is None: continue
                    v = self.variant(ident)
                    if column is None and not v['selected_for_generation']: continue
                    settings = copy.deepcopy(self.data['settings'])
                    first, last = self.file(v['start']), self.file(v['end'])
                    if not first.is_file() or not last.is_file(): raise ValueError(f"{v['name']}: select existing images.")
                    previous = None; source = None
                    prior_id = self.data['columns'][index - 1]
                    if v.get('use_left_latent', True) and prior_id:
                        prior = self.variant(prior_id); result = self.selected_result(prior)
                        if result and result['end_hash'] == digest(first) and (result['width'], result['height'], result['fps']) == (settings['width'], settings['height'], settings['fps']):
                            candidate = self.file(result['latent'])
                            if candidate.is_file():
                                previous = candidate
                                source = {'variant_id': prior['id'], 'result_id': result['id']}
                    count = int(v.get('latent_elements', 1))
                    target_length = (int(v['duration']) * settings['fps']) // 8 + 1
                    if previous and count > min(target_length, (result['duration'] * result['fps']) // 8 + 1):
                        raise ValueError(f"{v['name']}: not enough elements in the left latent or target clip.")
                    next_latent = None; right_source = None
                    if v.get('use_right_latent', False):
                        next_id = self.data['columns'][(index + 1) % len(self.data['columns'])]
                        if not next_id:
                            raise ValueError(f"{v['name']}: no selected clip on the right for the latent.")
                        following = self.variant(next_id); following_result = self.selected_result(following)
                        if not following_result or following_result['start_hash'] != digest(last) or (following_result['width'], following_result['height'], following_result['fps']) != (settings['width'], settings['height'], settings['fps']):
                            raise ValueError(f"{v['name']}: the right clip must be complete and compatible, with a matching image.")
                        next_latent = self.file(following_result['latent'])
                        if not next_latent.is_file(): raise ValueError(f"{v['name']}: right latent not found.")
                        start = max(0, 4 - count)
                        available = (following_result['duration'] * following_result['fps']) // 8 + 1
                        if start + count > available or count >= target_length:
                            raise ValueError(f"{v['name']}: not enough elements in the right latent or target clip.")
                        if previous and count * 2 >= target_length:
                            raise ValueError(f"{v['name']}: the anchored edges cover the entire video; reduce latent elements or increase duration.")
                        right_source = {'variant_id': following['id'], 'result_id': following_result['id'], 'start': start, 'length': count}
                    result_id = uuid.uuid4().hex
                    dest = self.path / 'variants' / ident / 'generations' / result_id
                    dest.mkdir(parents=True, exist_ok=False)
                    snapshot_start = dest / ('start' + first.suffix.lower())
                    snapshot_end = dest / ('end' + last.suffix.lower())
                    shutil.copyfile(first, snapshot_start); shutil.copyfile(last, snapshot_end)
                    seed = int.from_bytes(os.urandom(8), 'big') % (2**63)
                    overlap = count
                    request = GenerationRequest(snapshot_start, snapshot_end, v['prompt'] or settings['default_prompt'], int(v['duration']), settings['width'], settings['height'], settings['fps'], seed, previous, overlap, dest, next_latent, v.get('skip_image_if_latent', True))
                    self.job['message'] = f"Column {index+1}: {v['name']}"
                def progress(message):
                    with self.lock: self.job['message'] = f'Column {index+1}: {message}'
                result = generator.generate(request, progress)
                with self.lock:
                    record = {'id': result_id, 'video': str(result.video.relative_to(self.path)), 'latent': str(result.latent.relative_to(self.path)), 'start': str(snapshot_start.relative_to(self.path)), 'end': str(snapshot_end.relative_to(self.path)), 'start_hash': digest(snapshot_start), 'end_hash': digest(snapshot_end), 'prompt': request.prompt, 'start_name': v.get('start_name', ''), 'end_name': v.get('end_name', ''), 'duration': request.duration, 'fps': request.fps, 'width': request.width, 'height': request.height, 'seed': seed, 'source': source, 'right_source': right_source, 'latent_elements': count, 'skip_image_if_latent': request.skip_image_if_latent, 'overlap': overlap if source else 0, 'created': int(time.time())}
                    v['results'].append(record); v['selected_result'] = result_id
                    self._save()
            with self.lock: self.job['message'] = 'Generation complete'
        except Exception as error:
            with self.lock: self.job['error'] = str(error); self.job['message'] = 'Generation stopped'
        finally:
            with self.lock: self.job['running'] = False

    def start_loop_decode(self, generator):
        with self.lock:
            self.require(); self._idle()
            self.job = {'running': True, 'message': 'Decoding loop', 'error': None}
            threading.Thread(target=self._loop_decode, args=(generator,), daemon=True).start()

    def _loop_decode(self, generator):
        try:
            output = decode_loop(self, generator)
            with self.lock:
                self.job['message'] = 'Loop decoded'
                self.job['output'] = str(output.relative_to(self.path))
        except Exception as error:
            with self.lock:
                self.job['message'] = 'Loop decoding stopped'
                self.job['error'] = str(error)
        finally:
            with self.lock: self.job['running'] = False

    def start_montage(self):
        with self.lock:
            self.require(); self._idle()
            self.job = {'running': True, 'message': 'Assembling video', 'error': None}
            threading.Thread(target=self._montage, daemon=True).start()

    def _montage(self):
        from framewheel.montage import assemble
        try:
            result = assemble(self)
            with self.lock:
                self.job['message'] = 'Video assembled'
                self.job['output'] = str(result.relative_to(self.path))
        except Exception as error:
            with self.lock:
                self.job['error'] = str(error)
                self.job['message'] = 'Assembly stopped'
        finally:
            with self.lock: self.job['running'] = False
