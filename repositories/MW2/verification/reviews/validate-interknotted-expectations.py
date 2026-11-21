import json,zipfile,hashlib
from pathlib import Path
from lxml import etree
root=Path(r'C:\Users\Nikoles\Documents\MW2\verification\reviews')
audit=json.loads((root/'interknotted-source-expectations.json').read_text(encoding='utf-8'))
source=Path(audit['source']['path'])
with zipfile.ZipFile(source) as archive:
 doc=etree.fromstring(archive.read('word/document.xml'))
 ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
 assert not doc.findall('.//w:txbxContent',ns)
 assert hashlib.sha256(source.read_bytes()).hexdigest()==audit['source']['sha256']
assert sum(audit['metrics']['direct_spans_by_speaker'].values())==450
assert sum(audit['metrics']['direct_paragraphs_by_speaker'].values())==411
assert sum(audit['metrics']['direct_spans_by_act'].values())==450
assert len(audit['literal_quoted_spans'])==452
assert len(set(q['id'] for q in audit['literal_quoted_spans']))==452
assert all(q['speaker_key'] and q['scene_key'] for q in audit['literal_quoted_spans'] if q['kind']=='direct_speech')
print('Audit totals, 452 unique quote anchors, direct-speech attribution coverage, source hash and absence of text boxes verified.')
