"""File/JSON/hash adapter for the pure-Lua device planner. No application/network execution."""
import base64
import json
from pathlib import Path


def snapshot(args, h):
    root, manifest, pages, devices = h.source_root(args.project)
    selected = [manifest.name]
    for directory, suffixes, recursive in [(root / pages, {'.tui', '.lua'}, True),
                                           (root / devices, {'.json'}, False)]:
        h.regular(directory, exists=False)
        if not directory.is_dir(): raise h.TaskError('missing_directory', str(directory))
        # Inspect directories before traversal; no linked subtree is followed.
        pending = [directory]
        while pending:
            parent = pending.pop(); h.regular(parent, exists=False)
            for p in sorted(parent.iterdir()):
                h.regular(p, exists=False)
                if p.is_dir():
                    if recursive: pending.append(p)
                elif p.is_file() and p.suffix.lower() in suffixes:
                    selected.append(p.relative_to(root).as_posix())
                    if len(selected) > 256: raise h.TaskError('project_scope_limit', 'At most 256 native files; do not treat partial scope as complete')
    if (root / 'simulation.json').exists(): selected.append('simulation.json')
    files = h.snapshot(root, manifest, pages, devices, selected)
    hashes = [dict(path=f['path'], sha256=f['sha256']) for f in sorted(files, key=lambda f: f['path'])]
    token = h.sha(json.dumps(hashes, sort_keys=True, separators=(',', ':')).encode())
    scripts = []
    def script_fields(node, path, file):
        if isinstance(node, dict):
            for k, value in node.items():
                at = path + [k]
                if isinstance(value, str) and value and k.endswith('ScriptBase64'):
                    try: value = base64.b64decode(value, validate=True).decode('utf-8')
                    except (ValueError, UnicodeError): raise h.TaskError('unreadable_script', file)
                    scripts.append(dict(path=file, jsonPath=at, content=value))
                elif isinstance(value, str) and value and k in ('lua_str', 'script', 'code'):
                    scripts.append(dict(path=file, jsonPath=at, content=value))
                else: script_fields(value, at, file)
        elif isinstance(node, list):
            for i, value in enumerate(node): script_fields(value, path + [i], file)
    for f in files:
        if f['kind'] == 'lua': scripts.append(dict(path=f['path'], content=f['content']))
        else: script_fields(f['content'], [], f['path'])
    return root, manifest, pages, devices, dict(files=files, devicePaths={f['path']: True for f in files if f['path'].startswith(devices + '/')},
        devicesDirectory=devices, manifest=manifest.name, sourceSnapshotSha256=token, fileHashes=hashes, scripts=scripts)


def capability(device, h):
    """Reuse metadata projection. Automatic arithmetic is intentionally narrow."""
    if str(device.get('deviceId')) == '0' or device.get('driverId') == 'local_hmi':
        return dict(segments={'lb': dict(unit='bit', minimum=0, maximum=65535, write=True),
                              'lw': dict(unit='word', minimum=0, maximum=65535, write=True),
                              'rw': dict(unit='word', minimum=0, maximum=65535, write=True)})
    driver = device.get('driverId', '').casefold()
    interface = {'modbus_tcp': 'Ethernet', 'modbus_rtu': 'COM'}.get(driver)
    if not interface: return None
    import hmi
    ext = device.get('driverProperties', {}).get('extProperties', {})
    cap = hmi.device_capability(driver, ext.get('model', ''), interface)
    if not cap or not cap.get('interfaceKnown'): return None
    # Both generic drivers use the same PDU offsets and segment reference numbers.
    # Do not apply these rules to vendor variants, even when they advertise Modbus.
    if driver == 'modbus_rtu' and (device.get('interface', {}).get('mode') != 1
            or ext.get('model') != 'Modbus RTU'): return None
    address_base, issue = hmi.resolve_generic_modbus_tcp_address_base(ext, cap)
    if issue: raise h.TaskError('invalid_address_base', issue)
    segments = {}
    for row in cap['segments']:
        start = 0 if address_base == 0 else int(row[3])
        end = 65535 if address_base == 0 else min(int(row[4]), start + 65535, 99999)
        segments[row[1].casefold()] = dict(unit=row[2], minimum=start, maximum=end, write='w' in row[6])
    return dict(segments=segments)


def prepare(args, h, spec=None):
    from project_bindings import page_reads
    from project_references import POINT_ACCESS, action_write_targets
    root, manifest, pages, devices, req = snapshot(args, h)
    req['accessModes'] = POINT_ACCESS
    req['command'] = 'device-plan' if spec is not None else 'device-inspect'
    req['capabilities'], req['drafts'], req['draftCapabilities'] = {}, {}, {}
    for f in req['files']:
        if req['devicePaths'].get(f['path']):
            c = capability(f['content'], h)
            if c: req['capabilities'][str(f['content'].get('deviceId', '')).casefold()] = c
        elif f['path'].endswith('.tui') and f['content'].get('bindings'):
            # Use the same alias/descriptor resolution as refs and trace. Keep
            # these derived fields outside the serialized page document.
            f['pageBindings'] = {
                str(row['pathComponents'][1]): dict(target=row['node'], sourceKind=row['sourceKind'])
                for row in page_reads(f['content']) if row['pathComponents'][0] == 'bindings'
                and row['node'] and 'deviceId' in row['node']}
    for script in req['scripts']:
        script['actionWrites'] = [dict(line=line, target=target)
                                  for line, target in action_write_targets(script['content'])]
    if spec is not None:
        from device_defaults import create_defaults
        if not isinstance(spec, dict) or not isinstance(spec.get('operations'), list): raise h.TaskError('invalid_spec', 'Expected operations array')
        req['spec'] = spec
        for i, op in enumerate(spec['operations'], 1):
            if not isinstance(op, dict): raise h.TaskError('invalid_operation', 'Operation must be an object')
            if op.get('kind') == 'device.create':
                draft = create_defaults(h.SKILL, op.get('driverId', ''), op.get('model', ''), op.get('interface', ''), op.get('draftMode', 'metadataPreset'))
                req['drafts'][str(i)] = draft
                c = capability(draft['deviceDefaults'], h)
                if c: req['draftCapabilities'][str(i)] = c
    else:
        if not 0 <= args.offset or not 0 <= args.reference_offset or not 1 <= args.limit <= 200: raise h.TaskError('invalid_limit', 'offsets >= 0; limit 1..200')
        allowed={'name','displayName','segment','address','dataType','length','accessMode','bitStart','sampling','reporting','hasPointScript',
                 'nativeAccess','readable','writable','change','cycleMs'}
        if set(args.fields)-allowed: raise h.TaskError('invalid_fields','Use published point summary fields; identities are always retained')
        req.update(deviceIds=args.device_ids, pointIds=args.point_ids, offset=args.offset, referenceOffset=args.reference_offset, limit=args.limit,fields=args.fields)
    # Derive only actual default binding containers; writes require an interactive type.
    req['controlBindings'] = {}
    writable = {'edit', 'checkbox', 'radiobutton', 'switch-gauge', 'switch', 'multi_state_switch', 'combobox', 'listbox', 'slider', 'knob', 'button'}
    targets = set()
    for op in (spec or {}).get('operations', []):
        entries = op.get('targets', []) if op.get('kind') == 'binding.batch' else [op] if op.get('kind') == 'binding.set' else []
        if not isinstance(entries, list) or any(not isinstance(t, dict) for t in entries):
            raise h.TaskError('invalid_binding_batch', 'Expected explicit target objects')
        for target in entries:
            targets.add((target.get('page'), target.get('widgetId')))
    types = {w.get('widgetType') for f in req['files'] if f['kind'] == 'json' and isinstance(f['content'], dict)
             for w in f['content'].get('widgets', []) if isinstance(w, dict) and (f['path'], w.get('widgetId')) in targets}
    catalog = h.read_json(h.SKILL / 'catalogs/controls/authoritative-index.json') if types else {'controls': []}
    for entry in catalog['controls']:
        if entry['widgetType'] not in types: continue
        d = h.read_json(h.SKILL / 'catalogs/controls' / entry['defaults']).get('defaultProperties', {})
        typ = entry['widgetType']
        c = req['controlBindings'].setdefault(typ, dict(read=False, write=False))
        c['read'] |= isinstance(d.get('readDevice'), dict)
        c['write'] |= typ in writable and isinstance(d.get('writeDevice'), dict)
    # Metadata changes invalidate a stored plan, including selected defaults/types.
    stamp = dict(capabilities=req['capabilities'], drafts=req['drafts'], controlBindings=req['controlBindings'],
                 accessModes=req['accessModes'])
    req['capabilityStamp'] = h.sha(json.dumps(stamp, sort_keys=True, ensure_ascii=False).encode('utf8'))
    return root, manifest, pages, devices, req


def compute(args, h, spec):
    root, manifest, pages, devices, req = prepare(args, h, spec)
    result = h.run_lua(req, h.lua_executable(args.lua))
    if not result.get('ok'): raise h.TaskError(result['error']['code'], result['error']['message'])
    originals = {f['path']: f for f in req['files']}
    for entry in result['files']:
        op = entry['operation']; p = h.target_path(root, manifest, pages, devices, entry['path'], exists=op != 'create')
        old = p.read_bytes() if op != 'create' else None
        if op == 'create':
            if p.exists() or p.parent != root / devices: raise h.TaskError('path_exists', entry['path'])
            new = (json.dumps(h.strict_json(entry['content'].encode()), ensure_ascii=False, indent=2) + '\n').encode('utf8')
        elif op == 'delete':
            if p.parent != root / devices or p.name == 'local_hmi.json': raise h.TaskError('invalid_delete', entry['path'])
            new = None
            entry['originalUtf8'] = old.decode('utf-8-sig'); entry['originalBom'] = old.startswith(b'\xef\xbb\xbf')
        else: new = h.render(entry, old)
        if old is not None and h.sha(old) != entry['expectedSha256']: raise h.TaskError('stale_source', entry['path'])
        if new is not None and len(new) > h.MAX_BYTES: raise h.TaskError('output_too_large', entry['path'])
        entry['content'] = new.decode('utf-8-sig') if new is not None else None
        entry['bom'] = new is not None and new.startswith(b'\xef\xbb\xbf')
        entry['newSha256'] = h.sha(new) if new is not None else None
    warnings = h.history_plan_warnings(manifest,devices,originals,result['files'])
    if warnings:
        result['warnings'] = warnings
    result.update(projectRoot=str(root), spec=spec, capabilityStamp=req['capabilityStamp'])
    return result, (root, manifest, pages, devices), req


def invoke(args, h):
    if args.command == 'device-inspect':
        *_,req = prepare(args,h)
        return h.run_lua(req,h.lua_executable(args.lua))
    if args.command == 'device-plan':
        root,*_ = h.source_root(args.project);h.output_path(args.output,root)
        result,_,_ = compute(args,h,h.read_json(args.spec))
        raw=(json.dumps(result,ensure_ascii=False,indent=2)+'\n').encode('utf8')
        if len(raw)>h.MAX_BYTES*4: raise h.TaskError('output_too_large','Plan exceeds 32 MiB')
        h.write_new(args.output,raw)
        proposal = dict(ok=True,kind='hmi-device-proposal',path=str(Path(args.output).absolute()),sha256=h.sha(raw),changeCount=len(result['changes']),changes=result['changes'][:100],changesComplete=len(result['changes'])<=100,
                        files=[{k:e[k] for k in ['path','operation','expectedSha256','newSha256']} for e in result['files']],automaticExecution=False)
        if result.get('warnings'):
            proposal['warnings'] = result['warnings']
        return proposal
    raw=h.regular(args.plan).read_bytes()
    if len(raw)>h.MAX_BYTES*4 or h.sha(raw)!=args.plan_sha256: raise h.TaskError('plan_changed','Plan digest/size differs')
    plan=h.strict_json(raw)
    if plan.get('kind')!='hmi-device-plan-v1': raise h.TaskError('invalid_plan','Expected a device plan')
    fresh,(root,manifest,pages,devices),req=compute(args,h,plan['spec'])
    if fresh!=plan: raise h.TaskError('plan_changed','Recomputed source/capabilities/content differs')
    targets=[]
    for entry in plan['files']:
        p=h.target_path(root,manifest,pages,devices,entry['path'],exists=entry['operation']!='create')
        old=p.read_bytes() if p.exists() else None
        new=(b'\xef\xbb\xbf' if entry.get('bom') else b'')+entry['content'].encode('utf8') if entry['content'] is not None else None
        targets.append((p,old,new,entry))
    def verify():
        *_,current=snapshot(args,h)
        if current['sourceSnapshotSha256']!=plan['sourceSnapshotSha256']: raise h.TaskError('stale_project','A source file or directory membership changed')
    result = dict(ok=True, kind='hmi-device-commit', automaticReplay=False,
                  files=[dict(path=e['path'], operation=e['operation'], sha256=e['newSha256'])
                         for e in plan['files']])
    return h.commit_files(root, targets, args.receipt, round_result=result, preflight=verify,
                          manifest_path=manifest, warnings=plan.get('warnings'))
