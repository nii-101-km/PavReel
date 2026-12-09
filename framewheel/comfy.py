import copy
import json
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from framewheel.generator import Generator, GenerationResult


class ComfyGenerator(Generator):
    def __init__(self, base_url, comfy_path, template_path):
        self.base_url = base_url.rstrip('/')
        parsed = urllib.parse.urlparse(self.base_url)
        if parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1', 'localhost', '::1'):
            raise ValueError('ComfyUI must be a local HTTP server.')
        self.comfy_path = Path(comfy_path).expanduser().resolve()
        directory = Path(template_path).parent
        self.templates = {name: json.loads((directory / f'ltx25_{name}_api.json').read_text(encoding='utf-8')) for name in ('images', 'left', 'right', 'both')}

    def _json(self, path, payload=None):
        data = None if payload is None else json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(self.base_url + path, data=data, headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=15) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            detail = error.read().decode('utf-8', 'replace')
            raise RuntimeError(f'ComfyUI: HTTP {error.code}: {detail}') from error
        except urllib.error.URLError as error:
            raise RuntimeError(f'Could not connect to ComfyUI: {error.reason}') from error

    def check(self, mode='left'):
        info = self._json('/object_info')
        template = self.templates[mode]
        required = {node['class_type'] for node in template.values()}
        missing = sorted(required - info.keys())
        if missing:
            raise RuntimeError('Missing ComfyUI nodes: ' + ', '.join(missing))
        for node in template.values():
            for key, value in node['inputs'].items():
                if key not in ('unet_name', 'vae_name', 'clip_name') or not isinstance(value, str):
                    continue
                options = info[node['class_type']]['input']['required'].get(key, [[]])[0]
                if isinstance(options, list) and value not in options:
                    raise RuntimeError(f'ComfyUI model not found: {value}')
        if not (self.comfy_path / 'input').is_dir() or not (self.comfy_path / 'output').is_dir():
            raise RuntimeError('Choose a ComfyUI folder containing input and output directories.')

    def generate(self, request, progress):
        mode = 'both' if request.previous_latent and request.next_latent else 'left' if request.previous_latent else 'right' if request.next_latent else 'images'
        self.check(mode)
        graph = copy.deepcopy(self.templates[mode])
        identifier = uuid.uuid4().hex
        input_dir = self.comfy_path / 'input'
        def stage(source):
            name = 'framewheel_' + identifier + '_' + uuid.uuid4().hex + '_' + source.name
            shutil.copyfile(source, input_dir / name)
            return name
        graph['31']['inputs']['image'] = stage(request.first_image)
        graph['39']['inputs']['image'] = stage(request.last_image)
        if request.previous_latent:
            graph['264']['inputs']['latent'] = stage(request.previous_latent)
            graph['251:206']['inputs']['guiding_latent'] = ['264', 0]
        else:
            graph['251:206']['inputs'].pop('guiding_latent', None)
            graph.pop('264', None)
        if request.next_latent:
            graph['fw_right_load']['inputs']['latent'] = stage(request.next_latent)
            graph['fw_right_guide']['inputs']['guide_start'] = max(0, 4 - request.overlap)
            graph['fw_right_guide']['inputs']['guide_length'] = request.overlap
        if request.previous_latent and not request.skip_image_if_latent:
            graph['fw_left_image'] = {'class_type': 'LTXVAddGuide', 'inputs': {
                'positive': ['251:206', 0], 'negative': ['251:206', 1],
                'latent': ['251:206', 2], 'vae': ['251:229', 0],
                'image': ['251:199', 0], 'frame_idx': 0, 'strength': 0.7}}
            graph['251:204']['inputs'].update(positive=['fw_left_image', 0], negative=['fw_left_image', 1], latent=['fw_left_image', 2])
        if request.next_latent and request.skip_image_if_latent:
            source = 'fw_left_image' if 'fw_left_image' in graph else '251:206'
            for node in graph.values():
                for key, value in node['inputs'].items():
                    if isinstance(value, list) and len(value) == 2 and value[0] == '251:204':
                        node['inputs'][key] = [source, value[1]]
            graph.pop('251:204')
        graph['251:206']['inputs']['tail_length'] = request.overlap
        graph['251:252']['inputs']['value'] = request.prompt
        graph['251:198']['inputs']['value'] = request.duration
        graph['251:215']['inputs']['value'] = request.width
        graph['251:216']['inputs']['value'] = request.height
        graph['251:205']['inputs']['value'] = request.fps
        graph['251:196']['inputs']['noise_seed'] = request.seed
        graph['68']['inputs']['filename_prefix'] = 'framewheel/' + identifier + '_video'
        graph['263']['inputs']['filename_prefix'] = 'framewheel/' + identifier + '_latent'
        response = self._json('/prompt', {'prompt': graph, 'client_id': identifier})
        prompt_id = response['prompt_id']
        progress('Generating in ComfyUI')
        while True:
            history = self._json('/history/' + urllib.parse.quote(prompt_id))
            if prompt_id in history:
                item = history[prompt_id]
                status = item.get('status', {})
                if status.get('status_str') != 'success':
                    raise RuntimeError('ComfyUI generation failed: ' + json.dumps(status.get('messages', []), ensure_ascii=False))
                break
            time.sleep(2)
        outputs = item.get('outputs', {})
        def source(node, category):
            entries = outputs.get(node, {}).get(category, [])
            if not entries:
                raise RuntimeError(f'ComfyUI did not return {category} for node {node}.')
            entry = entries[0]
            base = (self.comfy_path / entry.get('type', 'output')).resolve()
            result = (base / entry.get('subfolder', '') / entry['filename']).resolve()
            if not result.is_relative_to(base):
                raise RuntimeError('Invalid ComfyUI output path.')
            return result
        video = source('68', 'images')
        latent = source('263', 'latents')
        request.destination.mkdir(parents=True, exist_ok=True)
        target_video = request.destination / ('video' + video.suffix)
        target_latent = request.destination / 'video.latent'
        shutil.copyfile(video, target_video)
        shutil.copyfile(latent, target_latent)
        return GenerationResult(target_video, target_latent)
