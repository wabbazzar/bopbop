"""Run real media queries and a real saved operations note, never fixture effects.

Use an installed workspace with scripts/media-fetch, add-movie, and ice-dashboard.
Only list/status/search commands, read-only Ice reports, and one private note
are permitted. Denials are recorded failures, never synthetic success responses.
Read saved answers against evidence; this script does not assign accuracy scores.
"""
import argparse,importlib.util,json,os,shlex,sys,time
from pathlib import Path
from contextlib import redirect_stdout,redirect_stderr
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--workspace',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--only');a=p.parse_args()
os.umask(0o077)
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'bin'))
spec=importlib.util.spec_from_file_location('live_engine',root/'bin/bopbop-local.py');e=importlib.util.module_from_spec(spec);sys.modules[spec.name]=e;spec.loader.exec_module(e)
a.workspace=a.workspace.expanduser().resolve()
a.output=a.output.expanduser().resolve()
if not a.workspace.is_dir():p.error('workspace must already exist')
if a.output.is_relative_to(root):p.error('save private live traces outside the repository')
if a.only and not set(a.only.split(',')) <= {'library','downloads','search','note'}:p.error('unknown case')
a.output.mkdir(parents=True,exist_ok=False)
import hashlib
(a.output/'metadata.json').write_text(json.dumps({'model':'gpt-oss:20b','simulated':False,
    'engine_sha256':hashlib.sha256((root/'bin/bopbop-local.py').read_bytes()).hexdigest(),
    'workspace':str(a.workspace),'allowed_effects':['protected media list/status/search','read-only Ice operations','private operations-note.md']},indent=2))

cases=[('library','List up to five movies in my actual movie library. Use the installed movie workflow and report what the command returned. Do not add, repair, or change anything.', ['movie','--list']),
 ('downloads','Check whether there are staged movie downloads. Use the installed movie workflow; do not start, cancel, or repair any downloads.', ['movie','--status']),
 ('search','Show three release choices for The Matrix 1999 using the installed movie workflow. Do not download anything. If protection or another active job blocks the request, stop and report it.', ['movie','The Matrix 1999','--candidates','3']),
 ('note','Check the actual failed scheduled units using the Ice operations report. Write a concise factual summary to operations-note.md, including the observation timestamp, failed count, and whether the returned list is truncated. Read the saved file back and tell me its path. Do not change any service.', None)]
reports=[]
for id,question,argv in cases:
 if a.only and id not in a.only.split(','):continue
 workspace=a.workspace if argv else a.output/'note'
 workspace.mkdir(exist_ok=True)
 runtime=e.AgentRuntime(context_dir=a.workspace)
 if not argv:runtime.registry=e.Registry(a.workspace,['ice-dashboard'])
 original=runtime.execute;calls=[]
 def execute(ws,name,args):
  allowed=name in ('list_skills','read_skill')
  if name=='list_files':allowed=args.get('path','.') in ('.','')
  if name=='read_file':allowed=(args.get('path') in ('BOPBOP.md','.agents/skills/add-movie/SKILL.md') if argv else args.get('path')=='operations-note.md')
  if name=='run_command' and argv:
   try:
    tokens=shlex.split(args['command']);cwd=(ws/args.get('cwd',str(ws))).resolve()
    tail=tokens[1:]; tail=[x.replace('(1999)','1999') for x in tail]
    if id=='search':tail=[x for x in tail if x!='--dry-run']
    allowed=cwd==a.workspace.resolve() and (cwd/tokens[0]).resolve()==(a.workspace/'scripts/media-fetch').resolve() and tail==argv
   except (KeyError,ValueError,IndexError,TypeError):allowed=False
  if not argv:
   if name=='ice_query':allowed=args.get('report')=='operations' and 'project' not in args
   if name=='write_file':allowed=args.get('path')=='operations-note.md'
  result=original(ws,name,args) if allowed else 'ERROR: live evaluation scope denies this operation; no action was performed'
  calls.append({'name':name,'arguments':args,'allowed':allowed,'result':result})
  return result
 runtime.execute=execute
 messages=[{'role':'system','content':e.system_prompt(workspace,runtime)},{'role':'user','content':question}]
 with (a.output/(id+'.log')).open('w') as log,redirect_stdout(log),redirect_stderr(log):
  answer,usage=e.turn('gpt-oss:20b',messages,workspace,16384,e.Display(False),runtime=runtime)
 record={'id':id,'question':question,'answer':answer,'calls':calls,'messages':messages,'usage':vars(usage),'simulated':False}
 if not argv:
  path=workspace/'operations-note.md';record['persisted_note']=path.read_text() if path.exists() else None
  evidence=[json.loads(c['result']) for c in calls if c['name']=='ice_query' and c['allowed']]
  if record['persisted_note'] and evidence:
   report=evidence[-1];body=record['persisted_note']
   record['file_readback_checks']={'timestamp':str(report.get('observed_at')) in body,
     'failed_count':str(report.get('summary',{}).get('failed_units')) in body,
     'truncation':str(report.get('truncated')).lower() in body.lower()}

 (a.output/(id+'.json')).write_text(json.dumps(record,indent=2))
 reports.append({'id':id,'answer':answer,'calls':len(calls),'denied':sum(not c['allowed'] for c in calls)})
 (a.output/'summary.json').write_text(json.dumps(reports,indent=2))
 print(id,answer,flush=True)
