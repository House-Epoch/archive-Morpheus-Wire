import json,re
from collections import Counter
from pathlib import Path
p=Path(r'C:\Users\Nikoles\Documents\MW2\verification\reviews')
doc=json.loads((p/'interknotted-source-paragraphs.json').read_text(encoding='utf-8'))
quoted=[]
for para in doc['paragraphs']:
  for index,match in enumerate(re.finditer(r'"([^"\n]*)"',para['text']),1):
    quoted.append({'id':para['anchor']+f'-Q{index}','paragraph':para['anchor'],'text':match.group(1),'context':para['text']})
print('Quoted spans',len(quoted),'distinct paragraphs',len(set(q['paragraph'] for q in quoted)))
print('Quote characters',sum(x['text'].count('"') for x in doc['paragraphs']))
print('Multiple spans',[(k,v) for k,v in Counter(q['paragraph'] for q in quoted).items() if v>1])
print('Story pages',sum(bool(re.fullmatch(r'STORY PAGE \d+',x['text'])) for x in doc['paragraphs']))
print('Act labels',Counter(x['text'] for x in doc['paragraphs'] if x['text'].startswith('ACT ')))
(p/'interknotted-quoted-spans.json').write_text(json.dumps(quoted,indent=2,ensure_ascii=False),encoding='utf-8')
(p/'interknotted-quoted-spans.txt').write_text('\n'.join(q['id']+' '+q['text'] for q in quoted),encoding='utf-8')
