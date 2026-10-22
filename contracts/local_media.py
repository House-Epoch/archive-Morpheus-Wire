"""File-first Morpheus media runtime; canonical state shares the graph lock.

Provider submission is claimed durably BEFORE leaving the process. Ambiguous
outcomes are reconciled, never retried. Agents may present cards, never confirm.
"""
from __future__ import annotations

import base64
import copy
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import time
from uuid import uuid4

from jsonschema import Draft202012Validator
from PIL import Image, ImageDraw

from contracts.local_mcp_runtime import ContractError, confined, digest
from contracts.higgsfield_local import HiggsfieldCLI, cli_model
from contracts.local_story_core import state_of as core_state, _evaluate, _project

STATE = '__morpheus_media__'
BRIDGE = Path(__file__).parent / 'morpheus_core/bridge.mjs'
OPS = frozenset('assemble_workspace cancel_provider_job collect_provider_job compose_board_sheets compose_director_board estimate_wave execute_provider_job finalize_media_upload frame_flag get_agent_policy get_approval_state get_execution_updates get_frame_review_state get_media_delivery get_profile get_provider_tool_schema get_stage_doctrine get_workflow_contract import_style_reference link_node_media list_media list_media_providers list_node_media list_provider_tools list_workflow_instructions plan_boards prepare_provider_job prepare_style_transfer raise_flag read_provider_job read_wave read_workflow_instruction rebase_choices recover_provider_job refresh_media_preview request_wave_approval reserve_media_upload run_link_media select_media set_clip_audio set_master_audio story_atom_approval story_atom_approve story_atom_frame_review story_atom_press unlink_node_media'.split())
READS = frozenset('estimate_wave get_agent_policy get_approval_state get_execution_updates get_frame_review_state get_media_delivery get_profile get_provider_tool_schema get_stage_doctrine get_workflow_contract list_media list_media_providers list_node_media list_provider_tools list_workflow_instructions plan_boards read_provider_job read_wave read_workflow_instruction refresh_media_preview'.split())


def uid(prefix):
    return prefix + '_' + uuid4().hex


def need(ok, message):
    if not ok:
        raise ContractError(message)


def story_hash(doc):
    # Provider progress, derived media and reviews do not rewrite the story.
    # Bind its actual content/revisions; bind media bytes separately via inputs.
    tables=core_state(doc)['tables']
    if tables:
        transient={'media','updated_at','cover_media_id','frame_review','press_drafts','stale','stale_reason'}
        narrative={name:[{k:v for k,v in row.items() if k not in transient} for row in rows]
                   for name,rows in tables.items() if name in {'sa_projects','sa_nodes','sa_time_points','sa_sources','sa_workspaces','sa_edges'}}
        auxiliary=[n for n in doc['nodes'] if n['id'] not in {STATE,'__story_atom_core__'} and not n.get('fields',{}).get('_mediaProjection') and not n.get('fields',{}).get('_storyAtomProjection')]
        return digest({'projectId':doc['projectId'],'tables':narrative,'auxiliary':auxiliary})
    return digest({'projectId':doc['projectId'], 'nodes':[n for n in doc['nodes'] if n['id'] != STATE and not n.get('fields',{}).get('_mediaProjection')],
                   'edges':[e for e in doc['edges'] if not e.get('_mediaProjection')]})


def state_of(doc):
    row = next((n for n in doc['nodes'] if n['id'] == STATE), None)
    return copy.deepcopy(row['fields']) if row else {'format':1,'jobs':{},'waves':{},'media':{},'links':{},'reservations':{},'events':[],
        'idempotency':{},'selections':{},'audio':{},'flags':{},'reviews':{},'rebase':{}}


def schema_for(name, snapshot):
    schema = copy.deepcopy(snapshot['tools'][name]['sourceInputSchema'])
    schema.setdefault('properties', {})['expectedRevision'] = {'type':'integer','minimum':0}
    if name == 'finalize_media_upload':
        schema['properties']['source_path'] = {'type':'string','minLength':1}
    if name == 'import_style_reference':
        schema['properties']['source_path'] = {'type':'string','minLength':1}
        schema['required'] = [k for k in schema.get('required',[]) if k != 'file'] + ['source_path']
    if name == 'list_node_media':
        schema['properties']['history'] = {'type':'boolean','default':False}
        schema['properties']['role'] = {'type':'string'}
    if name == 'get_provider_tool_schema':
        schema['properties']['model'] = {'type':'string','minLength':1,'maxLength':128}
    return schema


class LocalMedia:
    def __init__(self, service, provider=None, authority_path=None):
        self.service, self.store, self.root = service, service.store, service.root
        self._provider = provider
        # Consent and single-use consumption are host state, NEVER graph data.
        # Importing or editing a project cannot manufacture person approval.
        self.authority_path = Path(authority_path) if authority_path else Path(os.environ.get('LOCALAPPDATA') or Path.home())/'Morpheus Wire'/'media-approvals.sqlite3'

    def _authority(self):
        self.authority_path.parent.mkdir(parents=True,exist_ok=True)
        db=sqlite3.connect(self.authority_path,timeout=10)
        db.execute('CREATE TABLE IF NOT EXISTS approvals (root TEXT, job TEXT, hash TEXT, consumed INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(root,job))')
        db.execute('CREATE TABLE IF NOT EXISTS card_capabilities (hash TEXT PRIMARY KEY, root TEXT, job TEXT, manifest TEXT, version INTEGER, expires REAL, used INTEGER NOT NULL DEFAULT 0)')
        return db

    @property
    def provider(self):
        if self._provider is None:
            self._provider = HiggsfieldCLI()
        return self._provider

    def _commit(self, doc, state, db):
        doc['nodes'] = [n for n in doc['nodes'] if n['id'] != STATE and not n.get('fields',{}).get('_mediaProjection')]
        doc['edges'] = [e for e in doc['edges'] if not e.get('_mediaProjection')]
        doc['nodes'].append({'id':STATE,'type':'morpheus_media_state','fields':state})
        for m in state['media'].values():
            doc['nodes'].append({'id':m['media_id'],'type':'media','fields':{**{k:v for k,v in m.items() if k!='bytes'},'_mediaProjection':True}})
        for l in state['links'].values():
            if l['is_current']:
                if not any(n['id']==l['node'] for n in doc['nodes']):
                    row=next((r for rows in core_state(doc)['tables'].values() for r in rows if r.get('id')==l['node']),None)
                    need(row,'media link target no longer exists')
                    doc['nodes'].append({'id':l['node'],'type':'media_target','fields':{**row,'_mediaProjection':True}})
                doc['edges'].append({'from':l['node'],'to':l['media_id'],'relation':'media','_mediaProjection':True,'link_id':l['link_id']})
        doc['revision'] += 1
        self.store._write(doc)
        db.execute('DELETE FROM graph_index')
        db.execute('INSERT INTO graph_index VALUES (?,?,?)',(doc['revision'],len(doc['nodes']),len(doc['edges'])))

    def _event(self, state, kind, item):
        state['events'].append({'seq':len(state['events'])+1,'kind':kind,'id':item,'at':time.time()})

    def _flag(self,kind,message,node=None):
        if core_state(self.doc)['tables']:
            flag=self._core('__media_flag',{'kind':kind,'node':node,'message':message[:1000]},write=True)
        else:flag={'id':uid('flag'),'kind':kind,'message':message[:1000],'node':node,'status':'open'}
        self.state['flags'][flag['id']]=flag
        return flag

    def call(self, name, args):
        errors = list(Draft202012Validator(schema_for(name,self.service._schema_snapshot())).iter_errors(args))
        need(not errors, 'invalid media arguments: '+(errors[0].message if errors else ''))
        if name == 'execute_provider_job':
            return self._execute(args)
        with closing(sqlite3.connect(self.store.db_path,timeout=120,isolation_level='IMMEDIATE')) as db, db:
            db.execute('BEGIN IMMEDIATE')
            doc = self.store.read()
            need(not args.get('project_id') or args['project_id']==doc['projectId'],'project ID does not match this store')
            state = state_of(doc)
            before = digest(state)
            key = args.get('idempotency_key')
            request_hash = digest({'op':name,'args':{k:v for k,v in args.items() if k!='expectedRevision'}})
            if key and key in state['idempotency']:
                old=state['idempotency'][key]
                need(old['hash']==request_hash,'idempotency key reused with different payload')
                return {**copy.deepcopy(old['result']),'replayed':True,'revision':doc['revision']}
            if name not in READS:
                need(args.get('expectedRevision')==doc['revision'],'expectedRevision required and must match current graph')
                need(not db.execute('SELECT 1 FROM project_lease').fetchone(),'single-writer lease already held')
            self.doc,self.state=doc,state
            result=self._dispatch(name,args)
            if digest(state)!=before:
                need(name not in READS,'read-only media operation changed state')
                if key: state['idempotency'][key]={'hash':request_hash,'result':copy.deepcopy(result)}
                self._event(state,name,result.get('job_id') or result.get('media_id') or result.get('wave_id'))
                self._commit(doc,state,db)
            return {**result,'revision':doc['revision']}

    def _asset(self, media_id):
        m=self.state['media'].get(media_id)
        need(m and m['status']=='ready','media is not ready')
        path=confined(self.root,m['clean_path'])
        need(path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==m['sha256'],'media bytes changed or missing')
        return m

    def _node(self,node):
        native=core_state(self.doc)['tables']
        need(any(n['id']==node for n in self.doc['nodes']) or any(r.get('id')==node for rows in native.values() for r in rows),'unknown graph node: '+str(node))

    def _core(self, operation, args, write=False):
        current=core_state(self.doc)
        need(current['tables'],'native Story Atom project required')
        out=_evaluate(operation,{'project_id':self.doc['projectId'],**args},current['tables'])
        if write:
            _project(self.doc,{**current,'tables':out['tables']})
        return out['result']

    def _ingest(self,path,*,media_id=None,internal=False,details=None):
        source=confined(self.root,str(path))
        need(source.is_file() and 0<source.stat().st_size<=52428800,'media file missing or exceeds 50 MiB')
        data=source.read_bytes(); mid=media_id or uid('media')
        directory=confined(self.root,'media/'+mid);directory.mkdir(parents=True,exist_ok=True)
        image=None
        try:
            with Image.open(source) as im:
                im.load(); image=im.convert('RGB'); fmt=im.format
            mime={'PNG':'image/png','JPEG':'image/jpeg','WEBP':'image/webp'}.get(fmt)
            need(mime,'unsupported image MIME')
        except OSError:
            info=self._probe(source)
            video=any(s['codec_type']=='video' for s in info['streams'])
            audio=any(s['codec_type']=='audio' for s in info['streams'])
            need(video or audio,'not a supported media file')
            formats=info['format']['format_name'].split(',')
            need(bool(set(formats)&({'mov','mp4','webm'} if video else {'wav','ogg','mp3'})),'unsupported media container')
            mime=('video/webm' if 'webm' in formats else 'video/mp4') if video else ('audio/wav' if 'wav' in formats else 'audio/ogg' if 'ogg' in formats else 'audio/mpeg')
        ext={'image/png':'.png','image/jpeg':'.jpg','image/webp':'.webp','video/mp4':'.mp4','video/webm':'.webm','audio/wav':'.wav','audio/ogg':'.ogg','audio/mpeg':'.mp3'}[mime]
        clean=directory/('clean'+ext)
        if clean.exists(): need(clean.read_bytes()==data,'refusing to overwrite different media')
        else: clean.write_bytes(data)
        display=directory/'display.webp';tagged=directory/('tagged'+('.png' if image else ext))
        original_size=image.size if image else None
        if image:
            image.thumbnail((1600,1600));image.save(display,'WEBP',quality=88)
            with Image.open(clean) as im:
                im=im.convert('RGB'); canvas=Image.new('RGB',(im.width,im.height+56),'black');canvas.paste(im,(0,56))
                ImageDraw.Draw(canvas).text((12,18),str((details or {}).get('label') or mid),fill='white');canvas.save(tagged,'PNG')
        else:
            shutil.copyfile(clean,tagged)
            if mime.startswith('video/'):
                self._ffmpeg(['-i',str(clean),'-frames:v','1','-vf','scale=640:-1',str(display)])
            else:
                self._ffmpeg(['-i',str(clean),'-filter_complex','showwavespic=s=640x180:colors=white','-frames:v','1',str(display)])
        m={'media_id':mid,'status':'ready','mime_type':mime,'size':len(data),'sha256':hashlib.sha256(data).hexdigest(),
           'clean_path':clean.relative_to(self.root).as_posix(),'display_path':display.relative_to(self.root).as_posix(),
           'tagged_path':tagged.relative_to(self.root).as_posix(),'internal':internal,'details':details or {}}
        if image: m.update(width=original_size[0],height=original_size[1])
        else: m['duration_ms']=round(float(info['format'].get('duration',0))*1000)
        self.state['media'][mid]=m
        return m

    @staticmethod
    def _probe(path):
        p=subprocess.run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)],capture_output=True,text=True,timeout=30,
                         creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        need(p.returncode==0,'ffprobe could not validate media')
        return json.loads(p.stdout)

    @staticmethod
    def _ffmpeg(args):
        p=subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y',*args],capture_output=True,timeout=120,
                         creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        need(p.returncode==0,'ffmpeg media processing failed')

    def _link(self,p):
        m=self._asset(p['media_id'])
        need(bool(p.get('node')) != bool(p.get('targets')),'exactly one of node or targets required')
        targets=p.get('targets') or [{'node':p['node'],'time_point':p.get('time_point')}]
        for t in targets: self._node(t['node'])
        if m['mime_type'].startswith('image/'):
            labels=sorted({t['node'] for t in targets}|{l['node'] for l in self.state['links'].values() if l['media_id']==m['media_id'] and l['is_current']})
            label=('STYLE REFERENCE ONLY | ' if p['role']=='style_ref' else '')+' | '.join(labels)
            tag=confined(self.root,'media/'+m['media_id']+'/tagged_'+digest(label)[:16]+'.png')
            with Image.open(confined(self.root,m['clean_path'])) as im:
                im=im.convert('RGB');canvas=Image.new('RGB',(im.width,im.height+56),'black');canvas.paste(im,(0,56))
                ImageDraw.Draw(canvas).text((8,18),label,fill='white');canvas.save(tag,'PNG')
            m['tagged_path']=tag.relative_to(self.root).as_posix()
        links=[]
        for t in targets:
            slot=p.get('slot',p['role']); workspace=p.get('workspace_id')
            for old in self.state['links'].values():
                if not p.get('_history_only') and old['is_current'] and (old['node'],old['slot'],old.get('workspace_id'))==(t['node'],slot,workspace):
                    if core_state(self.doc)['tables']:self._core('__media_unlink',old,write=True)
                    old['is_current']=False
            row={**p,**t,'link_id':uid('link'),'slot':slot,'is_current':not p.get('_history_only',False),'variant':'clean',
                 'request_seq':p.get('_request_seq',self._next_sequence())}
            row.pop('targets',None); self.state['links'][row['link_id']]=row;links.append(row)
            if row['is_current'] and core_state(self.doc)['tables'] and p['role']!='assembly':
                self._core('__media_link',{k:row[k] for k in ('link_id','node','media_id','role','workspace_id','time_point','rebase','slot') if row.get(k) is not None},write=True)
        return {'links':links,'media':m}

    def _compositor(self,name,args):
        assets={}
        def references(value):
            if isinstance(value,str):return {value} if value.startswith('media_') else set()
            if isinstance(value,dict):return set().union(*(references(v) for v in value.values()),set())
            if isinstance(value,list):return set().union(*(references(v) for v in value),set())
            return set()
        wanted=references(args)|references(self.state['audio'].get(args.get('workspace_id'),{}))
        for mid,m in self.state['media'].items():
            if mid not in wanted:continue
            self._asset(mid)
            assets[mid]={**m,'object_path':mid,'variant':'clean','bytes':base64.b64encode(confined(self.root,m['clean_path']).read_bytes()).decode()}
            tid=mid+'_tagged'
            assets[tid]={**m,'media_id':tid,'object_path':tid,'variant':'tagged','bytes':base64.b64encode(confined(self.root,m['tagged_path']).read_bytes()).decode()}
            assets[mid]['tagged']={'media_id':tid,'status':'ready'}
        request={'operation':name,'arguments':args,'assets':assets,'links':list(self.state['links'].values()),'audio':self.state['audio'].get(args.get('workspace_id'),{})}
        p=subprocess.run(['node',str(BRIDGE)],input=json.dumps(request),text=True,encoding='utf-8',capture_output=True,timeout=180,
                         creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        try: result=json.loads(p.stdout)
        except ValueError: raise ContractError('local compositor failed')
        for flag in result.get('flags',[]):self._flag(flag.get('kind','other'),flag.get('message','Compositor finding'),flag.get('node'))
        need(p.returncode==0,result.get('error','local compositor failed'))
        for mid,m in result['assets'].items():
            if mid in assets or m.get('variant')=='tagged': continue
            out=confined(self.root,'media/'+mid+'/compositor-output');out.parent.mkdir(parents=True,exist_ok=True)
            out.write_bytes(base64.b64decode(m['bytes']))
            self._ingest(out,media_id=mid,internal=m.get('internal',False),details=m.get('details',{}))
        for link in result['links']:
            if link.get('variant')=='clean': self._link({**link,'_history_only':args.get('_history_only',False),**({'_request_seq':args['_request_seq']} if '_request_seq' in args else {})})
        return result['result']

    def _prepare(self,p):
        need(p['provider']=='higgsfield','Higgsfield is the only media provider')
        need(p['tool'] in {'generate_image','generate_video','generate_audio'},'unsupported provider operation')
        need(p.get('prompt_field','params.prompt')=='params.prompt','prompt must use params.prompt')
        payload=copy.deepcopy(p.get('arguments',{}).get('params',{}));payload['prompt']=p['prompt']
        routes=self._compositor('routes',{})['routes'];route=routes.get(p['route'])
        need(route and p['tool']==route['tool'],'request does not match pinned route')
        need(payload.get('model') in {route['model'],route.get('fallback'),cli_model(route['model']),cli_model(route.get('fallback'))},'model does not match pinned route')
        defaults=route.get('args',{}) if cli_model(payload.get('model'))==cli_model(route['model']) else route.get('fallback_args',{})
        payload={**defaults,**payload}
        payload['model']=cli_model(payload['model'])
        schema=self.provider.schema(payload.get('model',''))
        allowed={v['name']:v for v in schema.get('params',[])}
        need(allowed,'provider returned no parameter schema')
        payload={**{k:copy.deepcopy(v['default']) for k,v in allowed.items() if v.get('default') is not None},**payload}
        need(set(payload)-{'model'} <= set(allowed),'provider payload has unknown parameters')
        for key,rule in allowed.items():
            if rule.get('required'): need(key in payload,'missing provider parameter: '+key)
            if key in payload and rule.get('enum'): need(payload[key] in rule['enum'],'invalid provider value: '+key)
        need(not payload.get('enable_web_search') and not payload.get('enable_image_search'),'external search is disabled')
        if p['tool']=='generate_video':
            need(p.get('allow_above_480p') or payload.get('resolution','480p')=='480p','video above 480p requires explicit request')
        inputs=[]
        for entry in p.get('inputs',[]):
            m=self._asset(entry['media_id']); role=entry['role']
            need(role in {'image_references','video_references','audio_references','start_image','end_image'},'invalid input role')
            path=confined(self.root,m['tagged_path'])
            inputs.append({'media_id':m['media_id'],'role':role,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
            if role in {'start_image','end_image'}:
                need(role not in payload,'only one start or end image is allowed');payload[role]=str(path)
            else:payload.setdefault(role,[]).append(str(path))
        # Raw reference strings could auto-upload arbitrary files. Only assets
        # resolved and hashed above may cross the user's CLI boundary.
        for key in allowed:
            if 'reference' in key or key in {'start_image','end_image','mask'}:
                need(key not in p.get('arguments',{}).get('params',{}),'use confined media inputs, not raw provider references')
        association=copy.deepcopy(p.get('association'))
        if association:
            association.setdefault('workspace_id',p.get('workspace_id'))
            for target in association.get('targets') or [{'node':association.get('node')}]: self._node(target['node'])
        dissect=p.get('dissect') or ({'kind':'turnaround'} if p['route'] in {'cast_turnaround','identity_variant','cast_state','person_age','wardrobe','condition'} else None)
        if p['route'] in {'storyboard','prop_grid'}:need(dissect and dissect['kind']==p['route'],'route requires its frozen dissection map')
        quote=self.provider.estimate(payload)
        account=self.provider.profile()
        spec={'provider':'higgsfield','tool':p['tool'],'route':p['route'],'arguments':{'params':payload},'inputs':inputs,
              'association':association,'dissect':dissect,'dialogue':p.get('dialogue',[]),'tag_details':p.get('tag_details'),'workspace_id':p.get('workspace_id'),'account':digest([account['email'],account.get('workspace_id')]),
              'provider_schema_hash':digest(schema),'graph_hash':story_hash(self.doc),'source_revision':self.doc['revision'],'estimate':quote}
        jid=uid('job'); job={'job_id':jid,'project_id':self.doc['projectId'],'workspace_id':p.get('workspace_id'),
            'spec':spec,'manifest_hash':digest(spec),'state':'prepared','version':1,'created_at':time.time(),
            'request_seq':self._next_sequence(),
            'expires_at':time.time()+86400,'output_key':p.get('output_key'),'wave_id':p.get('wave_id'),'item_key':p.get('item_key')}
        if job['output_key']:
            for older in self.state['jobs'].values():
                if older.get('output_key')==job['output_key'] and older['state'] in {'prepared','approved'}:
                    older.update(state='cancelled',version=older['version']+1)
        self.state['jobs'][jid]=job
        return copy.deepcopy(job)

    def _job(self,args):
        job=self.state['jobs'].get(args['job_id']);need(job,'unknown provider job')
        if 'expected_version' in args: need(job['version']==args['expected_version'],'stale job version')
        return job

    def _binding(self,job):
        need(job['manifest_hash']==digest(job['spec']),'changed payload invalidates approval')
        need(job['spec']['graph_hash']==story_hash(self.doc),'changed graph invalidates approval')
        need(time.time()<job['expires_at'],'approval expired')
        spec=job['spec'];payload=spec['arguments']['params']
        if spec.get('tool')=='apply_rebase':
            need(spec.get('provider')=='local' and spec['links_hash']==digest(self.state['links']),'rebase media changed; reload the card')
            return
        route=self._compositor('routes',{})['routes'].get(spec.get('route'))
        need(spec.get('provider')=='higgsfield' and route and spec.get('tool')==route['tool'] and payload.get('model') in {cli_model(route['model']),cli_model(route.get('fallback'))},'invalid prepared provider route')
        need(spec.get('workspace_id')==job.get('workspace_id') and job['project_id']==self.doc['projectId'],'invalid prepared project binding')
        need(isinstance(payload.get('prompt'),str) and payload['prompt'].strip(),'prepared prompt required')
        need(not payload.get('enable_web_search') and not payload.get('enable_image_search'),'external search is disabled')
        # Imported graphs are untrusted too. Reconstruct every reference from
        # confined assets, then require exact equality with the frozen payload.
        expected={}
        for entry in job['spec']['inputs']:
            asset=self._asset(entry['media_id']);path=confined(self.root,asset['tagged_path'])
            need(hashlib.sha256(path.read_bytes()).hexdigest()==entry['sha256'],'changed input invalidates approval')
            role=entry['role'];need(role in {'image_references','video_references','audio_references','start_image','end_image'},'invalid prepared input role')
            if role in {'start_image','end_image'}:
                need(role not in expected,'duplicate start or end image');expected[role]=str(path)
            else:expected.setdefault(role,[]).append(str(path))
        for key in set(payload)|set(expected):
            if 'reference' in key or key in {'start_image','end_image','mask'}:
                need(key in expected and payload.get(key)==expected[key],'unbound provider media input')
        schema=self.provider.schema(payload.get('model',''))
        need(spec.get('provider_schema_hash')==digest(schema),'provider schema changed; prepare and approve a new request')
        allowed={r['name']:r for r in schema.get('params',[])}
        need(allowed and set(payload)-{'model'}<=set(allowed),'invalid prepared provider parameters')
        for key,rule in allowed.items():
            need(not rule.get('required') or key in payload,'missing prepared parameter: '+key)
            if key in payload and rule.get('enum'):need(payload[key] in rule['enum'],'invalid prepared provider value')
        association=spec.get('association') or {}
        for target in association.get('targets') or ([association] if association else []):self._node(target['node'])

    def confirm_card(self, job_id, manifest_hash, expected_version, capability=None):
        """Consume a one-time capability issued by the app's card handler.

        The subprocess is not a trust boundary by itself. No CLI/API issues
        capabilities; only a validated UI card response creates one in host state.
        """
        need(isinstance(capability,str) and len(capability)==64,'in-app card capability required')
        with closing(sqlite3.connect(self.store.db_path,timeout=10,isolation_level='IMMEDIATE')) as db,db:
            db.execute('BEGIN IMMEDIATE');self.doc=self.store.read();self.state=state_of(self.doc)
            job=self._job({'job_id':job_id,'expected_version':expected_version})
            self._binding(job)
            need(job['state']=='prepared' and job['manifest_hash']==manifest_hash,'card is stale or already used')
            with closing(self._authority()) as authority,authority:
                cap_hash=hashlib.sha256(capability.encode()).hexdigest()
                cap=authority.execute('SELECT root,job,manifest,version,expires,used FROM card_capabilities WHERE hash=?',(cap_hash,)).fetchone()
                need(cap and cap[:4]==(str(self.root),job_id,manifest_hash,expected_version) and cap[4]>time.time() and cap[5]==0,'in-app card capability invalid or expired')
                row=authority.execute('SELECT hash,consumed FROM approvals WHERE root=? AND job=?',(str(self.root),job_id)).fetchone()
                need(row is None or row==(manifest_hash,0),'approval already consumed or binding changed')
                authority.execute('INSERT OR IGNORE INTO approvals(root,job,hash) VALUES(?,?,?)',(str(self.root),job_id,manifest_hash))
                need(authority.execute('UPDATE card_capabilities SET used=1 WHERE hash=? AND used=0',(cap_hash,)).rowcount==1,'in-app card capability already used')
            job.update(state='approved',version=job['version']+1,confirmation={'source':'in_app_card','manifest_hash':manifest_hash,'at':time.time()})
            if job['spec']['tool']=='apply_rebase':
                job['result']=self._apply_rebase(job['spec']);job['state']='completed'
            self._event(self.state,'person_confirmed',job_id);self._commit(self.doc,self.state,db)
            return copy.deepcopy(job)

    def _execute(self,args):
        with closing(sqlite3.connect(self.store.db_path,timeout=120,isolation_level='IMMEDIATE')) as db,db:
            db.execute('BEGIN IMMEDIATE');self.doc=self.store.read();self.state=state_of(self.doc)
            need(args.get('project_id')==self.doc['projectId'],'project mismatch')
            need(args.get('expectedRevision')==self.doc['revision'],'stale graph revision')
            need(not db.execute('SELECT 1 FROM project_lease').fetchone(),'single-writer lease already held')
            job=self._job(args);self._binding(job)
            need(job['spec']['provider']=='higgsfield','local actions execute only through their in-app card')
            need(job['state']=='approved' and job.get('confirmation',{}).get('source')=='in_app_card','person must confirm the in-app approval card')
            need(job['confirmation']['manifest_hash']==job['manifest_hash'],'approval does not bind this payload')
            with closing(self._authority()) as authority,authority:
                row=authority.execute('SELECT hash,consumed FROM approvals WHERE root=? AND job=?',(str(self.root),job['job_id'])).fetchone()
                need(row and row==(job['manifest_hash'],0),'trusted host approval missing or already consumed')
            account=self.provider.profile()
            need(digest([account['email'],account.get('workspace_id')])==job['spec']['account'],'Higgsfield account changed; approve a new request')
            quote=self.provider.estimate(job['spec']['arguments']['params'])
            need(quote==job['spec']['estimate'],'provider estimate changed; approve a new request')
            # Recheck after every preflight call. Stage exact approved bytes in
            # a fresh private dispatch directory; provider never reads a live
            # mutable graph media path. No credentials are copied there.
            self._binding(job)
            payload=copy.deepcopy(job['spec']['arguments']['params'])
            staged=confined(self.root,'media/dispatch/'+job['job_id']+'/'+uuid4().hex)
            staged.mkdir(parents=True)
            for entry in job['spec']['inputs']:
                asset=self._asset(entry['media_id']);source=confined(self.root,asset['tagged_path']);data=source.read_bytes()
                need(hashlib.sha256(data).hexdigest()==entry['sha256'],'changed input invalidates approval')
                dest=staged/(entry['media_id']+source.suffix);dest.write_bytes(data)
                values=payload[entry['role']]
                payload[entry['role']]=str(dest) if isinstance(values,str) else [str(dest) if v==str(source) else v for v in values]
            with closing(self._authority()) as authority,authority:
                changed=authority.execute('UPDATE approvals SET consumed=1 WHERE root=? AND job=? AND hash=? AND consumed=0',(str(self.root),job['job_id'],job['manifest_hash'])).rowcount
                need(changed==1,'approval already consumed')
            job.update(state='dispatching',version=job['version']+1,claimed_at=time.time(),dispatch_payload=payload)
            self._event(self.state,'dispatch_claimed',job['job_id']);self._commit(self.doc,self.state,db)
            frozen=copy.deepcopy(job)
        # Never retry this call, including after a timeout, process death, or a
        # persistence failure. A future invocation sees the durable claim.
        try:
            response=self.provider.execute(frozen['dispatch_payload'])
            rows=response if isinstance(response,list) else [response]
            ids=[r.get('id') or r.get('job_id') for r in rows if isinstance(r,dict)]
            need(ids and all(ids),'provider response lacks job IDs; reconciliation required')
            outcome={'state':'response_received','provider_ids':ids,'provider_response':response}
        except Exception:
            outcome={'state':'reconciliation_required','error':'provider outcome unknown; never automatically resubmit'}
        with closing(sqlite3.connect(self.store.db_path,timeout=10,isolation_level='IMMEDIATE')) as db,db:
            db.execute('BEGIN IMMEDIATE');doc=self.store.read();state=state_of(doc);job=state['jobs'][frozen['job_id']]
            job.update(outcome,version=job['version']+1);self._event(state,job['state'],job['job_id']);self._commit(doc,state,db)
            return {**copy.deepcopy(job),'revision':doc['revision']}

    def _dispatch(self,name,a):
        s=self.state
        if name=='prepare_provider_job': return self._prepare(a)
        if name=='read_provider_job': return copy.deepcopy(self._job(a))
        if name=='cancel_provider_job':
            j=self._job(a);need(j['state'] in {'prepared','approved'},'only unsubmitted jobs can be cancelled');j.update(state='cancelled',version=j['version']+1);return copy.deepcopy(j)
        if name=='recover_provider_job':
            j=self._job(a)
            if j['state']=='approved':
                with closing(self._authority()) as authority:
                    row=authority.execute('SELECT consumed FROM approvals WHERE root=? AND job=?',(str(self.root),j['job_id'])).fetchone()
                if row and row[0]:j.update(state='reconciliation_required',version=j['version']+1,error='approval consumed before durable dispatch; never automatically resubmit')
            if j['state']=='dispatching':
                need(time.time()-j['claimed_at']>120,'execution lease has not expired')
                j.update(state='reconciliation_required',version=j['version']+1)
            return copy.deepcopy(j)
        if name=='get_execution_updates':
            events=[e for e in s['events'] if e['seq']>a.get('after_seq',0)];selected=events[:a.get('limit',50)]
            return {'events':selected,'next_seq':selected[-1]['seq'] if selected else a.get('after_seq',0),'has_more':len(selected)<len(events)}
        if name=='get_profile':
            p=self.provider.profile();return {'id':digest(p['email']),'provider':'higgsfield','credits':p.get('credits'),'plan':p.get('subscription_plan_type')}
        if name=='list_media_providers':
            p=self.provider.profile();return {'providers':[{'provider':'higgsfield','connected':True,'profile_id':digest(p['email'])}]}
        if name=='list_provider_tools':
            need(a['provider']=='higgsfield','only Higgsfield is allowed')
            catalog=self.provider.catalog();names=['generate_image','generate_video','generate_audio'];off=a.get('offset',0);limit=a.get('limit',20)
            return {'provider':'higgsfield','tools':[{'name':n,'input':'params.model plus live model parameters; use get_provider_tool_schema with model'} for n in names[off:off+limit]],'catalog':catalog,'total':len(names),'next_offset':off+limit if off+limit<len(names) else None}
        if name=='get_provider_tool_schema':
            need(a['provider']=='higgsfield','only Higgsfield is allowed')
            if a['tool'] in {'generate_image','generate_video','generate_audio'}:
                schema=self.provider.schema(a['model']) if a.get('model') else {'type':'object','required':['params'],'properties':{'params':{'type':'object','required':['model'],'properties':{'model':{'type':'string'}}}},'model_schema':'Supply model to read the live CLI parameter schema.'}
            else:schema=self.provider.schema(a['tool'])
            text=json.dumps(schema);off=a.get('offset',0);length=a.get('length',12000)
            return {'provider':'higgsfield','tool':a['tool'],'content':text[off:off+length],'schema_hash':digest(schema),'total_characters':len(text),'next_offset':off+length if off+length<len(text) else None}
        if name=='reserve_media_upload':
            mid=uid('media');path=confined(self.root,'media/uploads/'+mid+'/'+a['filename']);path.parent.mkdir(parents=True,exist_ok=True)
            s['reservations'][mid]={**a,'media_id':mid,'status':'reserved','upload_path':path.relative_to(self.root).as_posix()};return copy.deepcopy(s['reservations'][mid])
        if name=='finalize_media_upload':
            r=s['reservations'].get(a['media_id']);need(r and r['status']=='reserved','unknown or finalized reservation')
            path=confined(self.root,a.get('source_path') or r['upload_path']);need(path.is_file() and path.stat().st_size==r['size'],'upload size does not match reservation')
            m=self._ingest(path,media_id=r['media_id']);need(m['mime_type']==r['mime_type'],'upload MIME does not match reservation')
            r['status']='finalized';return copy.deepcopy(m)
        if name=='import_style_reference':
            need(not a.get('file'),'remote style downloads are disabled; use source_path')
            self._node(a['workspace_id']);m=self._ingest(confined(self.root,a['source_path']),details={'label':'STYLE REFERENCE ONLY'})
            need(m['mime_type'].startswith('image/'),'style reference must be an image')
            return self._link({'media_id':m['media_id'],'node':a['workspace_id'],'role':'style_ref','workspace_id':a['workspace_id']})
        if name=='link_node_media': return self._link(a)
        if name=='run_link_media': return {'results':[self._link({**l,'workspace_id':l.get('workspace_id')}) for l in a['links']]}
        if name=='unlink_node_media':
            l=s['links'].get(a['link_id']);need(l,'unknown media link');need(not l.get('retired'),'media link already retired')
            if core_state(self.doc)['tables']:self._core('__media_unlink',l,write=True)
            l['is_current']=False;l['retired']=True
            return {'link':l}
        if name in {'list_media','list_node_media'}:
            links=[l for l in s['links'].values() if (a.get('history') or l['is_current']) and (not a.get('node') or l['node']==a['node']) and (not a.get('role') or l['role']==a['role'])]
            mids={l['media_id'] for l in links} if name=='list_node_media' else set(s['media'])
            return {'media':[self._asset(mid) for mid in mids if not s['media'][mid].get('internal')],'links':links,'selection':s['selections'].get(a.get('session_id','default'))}
        if name in {'get_media_delivery','refresh_media_preview'}:
            ids=a.get('media_ids') or [a.get('media_id') or a.get('asset_id')];need(all(ids),'media id required')
            return {'media':[{**self._asset(mid),'delivery_path':self._asset(mid)['clean_path'],'preview_path':self._asset(mid)['display_path']} for mid in ids]}
        if name=='select_media':
            self._asset(a['media_id']);session=a.get('session_id','default');current=s['selections'].get(session,{'revision':0})
            need(current['revision']==a['expected_selection_revision'],'stale selection revision');current={'revision':current['revision']+1,'media_id':a['media_id']};s['selections'][session]=current;return current
        if name in {'plan_boards','compose_board_sheets','compose_director_board','assemble_workspace'}:
            if name!='plan_boards': self._node(a.get('node') or a['workspace_id'])
            if name=='assemble_workspace':
                size={'16:9':{'width':854,'height':480},'9:16':{'width':480,'height':854},'1:1':{'width':480,'height':480}}[a.get('frame','16:9')]
                a={**a,'size':size}
            try:return self._compositor(name,a)
            except ContractError as error:
                if name=='plan_boards':raise
                flag=self._flag('compositor_failed',str(error),a.get('node'))
                return {'status':'failed','error':str(error),'flag':flag}
        if name in {'set_master_audio','set_clip_audio'}:
            self._node(a['workspace_id']);audio=s['audio'].setdefault(a['workspace_id'],{})
            if name=='set_master_audio':
                m=self._asset(a['media_id']);need(m['mime_type'].startswith('audio/'),'master track must be audio')
                need(abs(m['duration_ms']/1000-a['duration_sec'])<0.2,'audio duration does not match file');audio['a1']={k:v for k,v in a.items() if k not in {'expectedRevision','idempotency_key'}}
            else:
                for mid in a['muted']: need(self._asset(mid)['mime_type'].startswith('video/'),'muted item must be a video')
                audio['muted']=list(a['muted'])
            return copy.deepcopy(audio)
        if name=='prepare_style_transfer':
            requests=self._compositor(name,a)['requests'];return {'jobs':[self._prepare(p) for p in requests]}
        if name in {'estimate_wave','request_wave_approval'}:
            result=self._wave(a)
            if name=='request_wave_approval':
                need(result['items'] and not result['unprepared'] and not result['unrouted'],'prepare exact provider payloads for every selected item before requesting approval')
                result.update(wave_id=uid('wave'),state='pending_approval',version=1)
                result['manifest_hash']=digest(result);s['waves'][result['wave_id']]=copy.deepcopy(result)
            return result
        if name=='read_wave':
            if a.get('wave_id'):
                need(a['wave_id'] in s['waves'],'unknown wave');w=s['waves'][a['wave_id']]
                need(not a.get('workspace_id') or w['workspace_id']==a['workspace_id'],'wave workspace mismatch')
                return self._wave_status(w)
            return {'waves':[self._wave_status(w) for w in s['waves'].values() if not a.get('workspace_id') or w['workspace_id']==a['workspace_id']]}
        if name in {'story_atom_approval','story_atom_approve','get_approval_state'}:
            need(a.get('action') not in {'confirm','retry_delivery'},'only the person can confirm the in-app card')
            jobs=[j for j in s['jobs'].values() if j.get('workspace_id')==a['workspace_id']]
            wave=None
            if a.get('wave_id'):
                wave=s['waves'].get(a['wave_id']);need(wave and wave['workspace_id']==a['workspace_id'],'unknown wave or workspace mismatch')
                ids={i['job_id'] for i in wave['items']};jobs=[j for j in jobs if j['job_id'] in ids]
            if a.get('job_id'):jobs=[j for j in jobs if j['job_id']==a['job_id']];need(jobs,'job workspace mismatch')
            if name=='story_atom_approve':
                target=wave or (jobs[0] if len(jobs)==1 else None)
                need(target and target['manifest_hash']==a['manifest_hash'] and target['version']==a['expected_version'],'approval presentation binding changed')
            return {'cards':copy.deepcopy(jobs),'wave':self._wave_status(wave) if wave else None,'confirmation_channel':'in_app_card_only','paid_approved':False}
        if name=='story_atom_press': raise ContractError('agent press cannot confirm a person action; use in-app card')
        if name in {'frame_flag','story_atom_frame_review','get_frame_review_state'}:
            tickets=s.get('review_tickets',{})
            if name=='get_frame_review_state':
                ticket=tickets.get(a['ticket']);need(ticket,'unknown frame review ticket')
                return {**copy.deepcopy(ticket),'decisions':list(s['reviews'].get(ticket['workspace_id'],{}).values()),'approval_required':True}
            workspace=a.get('workspace_id');reviews=s['reviews'].get(workspace,{})
            self._node(workspace)
            for d in a.get('decisions',[]):
                self._node(d['time_point'])
                if d.get('job_id'):
                    j=self._job(d);assoc=j['spec'].get('association') or {}
                    need(j['spec']['route']=='frame_regenerate' and j['workspace_id']==workspace and (assoc.get('time_point')==d['time_point'] or any(t.get('time_point')==d['time_point'] for t in assoc.get('targets',[]))),'not this frame regeneration job')
                reviews[d['time_point']]={**d,'paid_approved':False}
                if core_state(self.doc)['tables']:self._core('__media_frame',{'workspace_id':workspace,'time_point':d['time_point'],'value':d['value']},write=True)
            if a.get('decisions'):s['reviews'][workspace]=reviews
            result={'decisions':list(reviews.values()),'approval_required':True}
            if name=='story_atom_frame_review':
                points=a.get('time_points') or [d['time_point'] for d in a.get('decisions',[])]
                for point in points:self._node(point)
                ticket=uid('review');record={'ticket':ticket,'workspace_id':workspace,'time_points':points,'graph_hash':story_hash(self.doc)}
                s.setdefault('review_tickets',{})[ticket]=record;result.update(record)
            return result
        if name=='raise_flag':
            if a.get('node'):self._node(a['node'])
            return self._flag(a['kind'],a['message'],a.get('node'))
        if name=='rebase_choices':
            for r in a['rebase']:self._node(r['node'])
            need(len({r['node'] for r in a['rebase']})==len(a['rebase']),'one rebase choice per node')
            preview=self._wave({**a,'wave':'rebuild'}) if any(r['choice']=='rebase' for r in a['rebase']) else {'items':[],'unrouted':[],'estimate_credits':0}
            s['rebase'][a['workspace_id']]=copy.deepcopy(a['rebase'])
            spec={'provider':'local','tool':'apply_rebase','arguments':{'params':{'choices':a['rebase']}},'workspace_id':a['workspace_id'],'rebuild':preview['items'],
                  'graph_hash':story_hash(self.doc),'links_hash':digest(s['links']),'estimate':{'credits':0,'unit':'credits (local action only)'},'inputs':[]}
            jid=uid('job');s['jobs'][jid]={'job_id':jid,'project_id':a['project_id'],'workspace_id':a['workspace_id'],'spec':spec,'manifest_hash':digest(spec),'state':'prepared','version':1,'created_at':time.time(),'expires_at':time.time()+86400}
            return {'choices':a['rebase'],'restored':[],'would_restore':[r['node'] for r in a['rebase'] if r['choice']=='keep_old'],'rebuild':preview['items'],'unrouted':preview['unrouted'],'estimate_credits':preview['estimate_credits'],'paid_approved':False,'confirmation_channel':'in_app_card_only','card':copy.deepcopy(s['jobs'][jid])}
        if name=='collect_provider_job':
            return self._collect(a)
        if name in {'get_agent_policy','get_stage_doctrine','get_workflow_contract','list_workflow_instructions','read_workflow_instruction'}:
            return self._doctrine(name,a)
        raise ContractError('unimplemented media operation: '+name)

    def _wave_status(self,wave):
        result=copy.deepcopy(wave);states=[]
        for item in result['items']:
            job=self.state['jobs'].get(item['job_id']);state=job['state'] if job and job['manifest_hash']==item['manifest_hash'] else 'invalidated'
            try:
                if job and state in {'prepared','approved'}:self._binding(job)
            except ContractError:state='invalidated'
            item['state']=state;states.append(state)
        result['state']='completed' if states and all(s=='completed' for s in states) else 'approved' if states and all(s=='approved' for s in states) else 'pending_approval' if any(s=='prepared' for s in states) else 'attention_required'
        return result

    def _apply_rebase(self,spec):
        restored=[]
        for choice in spec['arguments']['params']['choices']:
            if choice['choice']!='keep_old':continue
            links=list(self.state['links'].values())
            for current in [l for l in links if l['is_current'] and l.get('rebase') and l['node']==choice['node'] and l.get('workspace_id') in {None,spec['workspace_id']}]:
                prior=[l for l in links if l.get('request_seq',0)<current.get('request_seq',0) and not l.get('retired') and (l['node'],l['slot'],l.get('workspace_id'))==(current['node'],current['slot'],current.get('workspace_id'))]
                if prior:
                    old=max(prior,key=lambda l:l.get('request_seq',0));out=self._link({**old,'rebase':False,'_history_only':False,'_request_seq':self._next_sequence()})
                    restored.append({'node':old['node'],'media_id':old['media_id'],'link_id':out['links'][0]['link_id']})
        return {'restored':restored,'rebuild':spec['rebuild'],'paid_approved':False,
                'next':'Prepare the listed rebuild requests and confirm each exact paid payload in its own in-app card.'}

    def _wave(self,a):
        self._node(a['workspace_id'])
        routes=self._compositor('routes',{})['routes']
        native=bool(core_state(self.doc)['tables'])
        if native:
            required=self._core('__media_stale' if a['wave']=='rebuild' else '__media_required',{'workspace_id':a['workspace_id']})['items']
            if a['wave']=='rebuild':
                for item in required:
                    link=next((l for l in self.state['links'].values() if l['node']==item['node'] and l['media_id']==item.get('media_id')),None)
                    item['slot']=link.get('slot') if link else None
        else:
            required=[{'node':j['spec'].get('association',{}).get('node'),'slot':j['spec']['route']} for j in self.state['jobs'].values()
                      if j.get('workspace_id')==a['workspace_id'] and j['state']=='prepared' and j['spec'].get('provider')=='higgsfield']
        items=[];unrouted=[];unprepared=[];seen=set()
        def matches(key,patterns):return any(key==p or ((p.endswith(':') or p.endswith('*')) and key.startswith(p.rstrip('*'))) for p in patterns)
        for entry in required:
            route=routes.get(entry['slot'])
            if not route:unrouted.append(entry);continue
            if a['wave']!='rebuild' and route.get('wave')!=a['wave']:continue
            key=entry['node']+':'+entry['slot']+((':'+entry['time_point']) if entry.get('time_point') else '')
            if key in seen:continue
            seen.add(key)
            if (a.get('include') and not matches(key,a['include'])) or matches(key,a.get('exclude',[])):continue
            job=next((j for j in self.state['jobs'].values() if j.get('workspace_id')==a['workspace_id'] and j['state']=='prepared' and j['spec'].get('route')==entry['slot'] and
                      ((j['spec'].get('association') or {}).get('node')==entry['node'] or any(t['node']==entry['node'] for t in (j['spec'].get('association') or {}).get('targets',[])))),None)
            if job:
                self._binding(job);quote=job['spec']['estimate'];binding={'job_id':job['job_id'],'manifest_hash':job['manifest_hash']}
            else:
                params={'model':cli_model(route['model']),**route.get('args',{})}
                if route.get('per_second'):params['duration']=min(30,max(5,len(entry.get('time_points') or [])*5 or 30))
                quote=self.provider.estimate(params);binding={};unprepared.append(key)
            items.append({**entry,'key':key,'route':entry['slot'],'model':route['model'],'estimate':quote,**binding})
        return {'workspace_id':a['workspace_id'],'wave':a['wave'],'items':items,'unrouted':unrouted,'unprepared':unprepared,
                'estimate_credits':sum(i['estimate']['credits'] for i in items),'unit':'Higgsfield credits','graph_hash':story_hash(self.doc)}

    def _next_sequence(self):
        return max((x.get('request_seq',0) for section in ('jobs','links') for x in self.state[section].values()),default=0)+1

    @staticmethod
    def _slots(association,workspace):
        a=association or {}
        return {(t['node'],a.get('slot',a.get('role')),a.get('workspace_id',workspace)) for t in (a.get('targets') or ([a] if a.get('node') else []))}

    def _late(self,job):
        slots=self._slots(job['spec'].get('association'),job.get('workspace_id'));seq=job.get('request_seq',0)
        for other in self.state['jobs'].values():
            if other.get('request_seq',0)>seq and ((job.get('output_key') and job.get('output_key')==other.get('output_key')) or slots & self._slots(other['spec'].get('association'),other.get('workspace_id'))):return True
        return any(l.get('request_seq',0)>seq and (l['node'],l['slot'],l.get('workspace_id')) in slots for l in self.state['links'].values())

    def _collect(self,a):
        job=self._job(a)
        if job['state']=='completed':return copy.deepcopy(job)
        need(job['state']=='response_received','job has no provider receipt to collect')
        receipts=[self.provider.read(i) for i in job['provider_ids']]
        # Do not guess a successful status or a URL from an unrelated response.
        if any(r.get('status') not in {'completed','succeeded','done'} for r in receipts):
            if any(r.get('status') in {'failed','cancelled','canceled'} for r in receipts):
                job.update(state='failed',version=job['version']+1)
                self._flag('provider_failure','Higgsfield job '+job['job_id']+' failed.',(job['spec'].get('association') or {}).get('node'))
                return copy.deepcopy(job)
            return {'job_id':job['job_id'],'state':'running','provider_receipts':receipts,'poll_after_seconds':5}
        media=[];late=self._late(job)
        for index,receipt in enumerate(receipts):
            need(isinstance(receipt.get('result_url'),str),'provider completed without a result URL')
            data=self.provider.download(receipt['result_url'])
            mid='media_'+hashlib.sha256((job['job_id']+':'+str(index)).encode()).hexdigest()[:32]
            target=confined(self.root,'media/'+mid+'/provider-result');target.parent.mkdir(parents=True,exist_ok=True)
            if target.exists():need(target.read_bytes()==data,'provider result changed during collection')
            else:target.write_bytes(data)
            m=self._ingest(target,media_id=mid,details={'provider':'higgsfield','provider_job_id':job['provider_ids'][index],'job_id':job['job_id']})
            if a.get('link',True) and job['spec'].get('association'):
                try:self._link({**job['spec']['association'],'media_id':mid,'_history_only':late,'_request_seq':job.get('request_seq',0)})
                except ContractError as error:
                    job['association_error']=str(error);self._flag('link_failed','Stored '+mid+' but linking failed: '+str(error))
            media.append(mid)
            if a.get('link',True) and job['spec'].get('dissect'):
                try:result=self._compositor('dissect',{'_history_only':late,'_request_seq':job.get('request_seq',0),
                        'job':{'job_id':job['job_id'],'project_id':job['project_id'],'workspace_id':job.get('workspace_id'),'spec':job['spec']},
                        'file':{'media_id':mid,'mime':m['mime_type'],'bytes':base64.b64encode(data).decode()}})
                except ContractError as error:
                    result={'error':str(error)};self._flag('dissect_failed','Stored '+mid+' but dissection failed: '+str(error))
                job.setdefault('dissection',[]).append(result)
            if index==0 and job['spec']['route'] in {'clip','clip_extend'}:job['dialogue_check']=self._check_dialogue(job,m)
        job.update(state='completed',media_ids=media,history_only=late,version=job['version']+1)
        return copy.deepcopy(job)

    def _check_dialogue(self,job,asset):
        points=job['spec'].get('dialogue',[])
        if not any(p.get('lines') for p in points):return {'outcome':'complete','struck':[p['time_point'] for p in points]}
        try:
            from contracts.local_transcription import transcribe
            transcript=transcribe(confined(self.root,asset['clean_path']))
            result=self._compositor('compare_dialogue',{'transcript':transcript,'time_points':points})
        except Exception:
            self._flag('dialogue_check_unavailable','Clip '+asset['media_id']+' could not be transcribed by the local Whisper installation. No extension was submitted.')
            return {'outcome':'unavailable'}
        if result['complete']:return {'outcome':'complete','struck':result['struck']}
        self._flag('dialogue_incomplete','Clip '+asset['media_id']+' has missing dialogue. Prepare an extension and obtain a fresh in-app approval.',result['first_missing'])
        return {'outcome':'flagged',**result,'extension_requires_new_approval':True}

    def _doctrine(self,name,a):
        catalog=json.loads(BRIDGE.with_name('doctrine.json').read_text(encoding='utf-8'))
        adaptation='Local file storage; Higgsfield CLI only. Agent prose, chat/voice consent and press tickets never approve spend. Use the in-app card for each exact frozen request; no automatic paid fallback or extension.'
        if name=='get_workflow_contract':
            return {'source_commit':catalog['source_commit'],'storage':'local','provider':'higgsfield',
                    'approval_options':{'in_app_card':True,'agent_confirmation':False},'stages':catalog['stages'],
                    'operations':sorted(OPS),'adaptation':adaptation}
        files=catalog['files']
        off=a.get('offset',0);length=a.get('length',12000)
        if name=='list_workflow_instructions':
            selected=[f for f in files if f['path'].startswith(a.get('prefix',''))];limit=a.get('limit',20)
            return {'files':[{k:v for k,v in f.items() if k!='text'} for f in selected[off:off+limit]],'total_files':len(selected),
                    'next_offset':off+limit if off+limit<len(selected) else None,'adaptation':adaptation}
        if name=='get_stage_doctrine':
            stage=next((s for s in catalog['stages'] if s['id']==a['stage']),None);need(stage,'unknown stage')
            selected=[f for f in files if any(f['path'].startswith(p) for p in stage['prefixes'])];limit=a.get('limit',10)
            return {'stage':a['stage'],'files':selected[off:off+limit],'total_files':len(selected),
                    'next_offset':off+limit if off+limit<len(selected) else None,'adaptation':adaptation}
        if name=='get_skill':
            if not a.get('name'):return {'skills':[{k:v for k,v in s.items() if k!='text'} for s in catalog['skills']],'adaptation':adaptation}
            entry=next((s for s in catalog['skills'] if s['name']==a['name']),None);need(entry,'unknown Morpheus skill');text=entry['text']
        elif name=='get_agent_policy':text=catalog['policy']
        else:
            entry=next((f for f in files if f['path']==a['path']),None);need(entry,'unknown instruction path');text=entry['text']
        return {'content':text[off:off+length],'offset':off,'total_characters':len(text),'next_offset':off+length if off+length<len(text) else None,'adaptation':adaptation}
