"""Agent-facing project-confined timeline tools using the same host as the UI."""
import json
import os
from pathlib import Path
import subprocess
from contracts.local_mcp_runtime import ContractError

OPS = {'timeline_read', 'timeline_save', 'timeline_render'}


def tools():
    timeline = {'type':'object', 'required':['version','revision','fps','width','height','tracks','clips'],
        'properties':{'version':{'const':1}, 'revision':{'type':'integer','minimum':0},
            'fps':{'type':'integer','minimum':1,'maximum':60},
            'width':{'type':'integer','minimum':16,'maximum':3840},
            'height':{'type':'integer','minimum':16,'maximum':2160},
            'tracks':{'type':'array','items':{'type':'object','required':['id','kind','name','muted'],
                'properties':{'id':{'type':'string'},'kind':{'enum':['video','audio']},'name':{'type':'string'},'muted':{'type':'boolean'}}}},
            'clips':{'type':'array','items':{'type':'object','required':['id','trackId','kind','path','start','trim','duration','volume'],
                'properties':{'id':{'type':'string'},'trackId':{'type':'string'},'kind':{'enum':['image','video','audio']},
                    'path':{'type':'string'},'start':{'type':'integer','minimum':0},'trim':{'type':'integer','minimum':0},
                    'duration':{'type':'integer','minimum':1},'volume':{'type':'number','minimum':0,'maximum':2}}}}}}
    return [{'name': name, 'description': description, 'inputSchema': schema} for name, description, schema in [
        ('timeline_read', 'Read the saved local Remotion timeline. All timings are integer frames; media paths are relative to this project.', {'type':'object','properties':{},'additionalProperties':False}),
        ('timeline_save', 'Save a complete edited timeline with revision conflict protection. Use timeline_read first and preserve version and revision. Every clip needs a unique id. Tracks layer in array order; timings are frames.', {'type':'object','properties':{'expectedRevision':{'type':'integer','minimum':0},'timeline':timeline},'required':['timeline','expectedRevision'],'additionalProperties':False}),
        ('timeline_render', 'Render the saved revision locally to an MP4. No provider call or paid generation. Return the actual file receipt.', {'type':'object','properties':{'expectedRevision':{'type':'integer','minimum':0}},'required':['expectedRevision'],'additionalProperties':False})]]


def call(root, name, arguments):
    from jsonschema import validate, ValidationError
    try:
        validate(arguments, next(t['inputSchema'] for t in tools() if t['name']==name))
    except ValidationError as exc:
        raise ContractError('Invalid timeline arguments: ' + exc.message) from exc
    entry=Path(__file__).parents[1]/'apps/morpheus-studio/electron/video-editor.cjs'
    env={k:v for k,v in os.environ.items() if k.upper() in {'PATH','PATHEXT','SYSTEMROOT','WINDIR','TEMP','TMP','LOCALAPPDATA','USERPROFILE','PROGRAMFILES','PROGRAMFILES(X86)','MORPHEUS_RENDER_BROWSER','PLAYWRIGHT_BROWSERS_PATH'}}
    result=subprocess.run(['node',str(entry),'rpc',str(root)],input=json.dumps({'operation':name,**arguments}),text=True,encoding='utf-8',capture_output=True,timeout=1800,env=env,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    if result.returncode:
        raise ContractError(result.stderr[-1500:])
    try:
        return json.loads(result.stdout)
    except ValueError as exc:
        raise ContractError('Local video host returned invalid JSON') from exc
