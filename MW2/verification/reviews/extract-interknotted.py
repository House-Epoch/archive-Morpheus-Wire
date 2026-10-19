import zipfile, hashlib, json, re
from pathlib import Path
from collections import Counter
from lxml import etree
source=Path(r'C:\Users\Nikoles\Dropbox\Inter_Knotted\InterKnotted_Episode_1_The_Last_Fall(1).docx')
output=Path(r'C:\Users\Nikoles\Documents\MW2\verification\reviews')
ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
def text_of(p):
    parts=[]
    for node in p.iter():
        tag=etree.QName(node).localname
        if tag in ('t','delText'): parts.append(node.text or '')
        elif tag=='tab': parts.append('\t')
        elif tag in ('br','cr'): parts.append('\n')
    return ''.join(parts)
with zipfile.ZipFile(source) as archive:
    doc=etree.fromstring(archive.read('word/document.xml'))
    body=doc.find('w:body',ns)
    paragraphs=[]
    for index,p in enumerate(body.findall('.//w:p',ns),1):
        style=p.find('w:pPr/w:pStyle',ns)
        paragraphs.append({'anchor':f'P{index:04d}','paragraph_index':index,'style_id':style.get('{'+ns['w']+'}val') if style is not None else None,'text':text_of(p)})
    extra={name:text_of(etree.fromstring(archive.read(name))) for name in archive.namelist() if re.match(r'word/(header\d+|footer\d+|footnotes|endnotes|comments)\.xml$',name)}
    summary={'source_path':str(source),'sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'byte_length':source.stat().st_size,'paragraph_count':len(paragraphs),'nonempty_paragraph_count':sum(bool(p['text'].strip()) for p in paragraphs),'tables':len(body.findall('.//w:tbl',ns)),'drawings':len(body.findall('.//w:drawing',ns)),'insertions':len(doc.findall('.//w:ins',ns)),'deletions':len(doc.findall('.//w:del',ns)),'comments':len(doc.findall('.//w:commentReference',ns)),'styles':dict(Counter(p['style_id'] or '(default)' for p in paragraphs)),'extra_parts':extra,'media_parts':[n for n in archive.namelist() if n.startswith('word/media/')],'paragraphs':paragraphs}
    (output/'interknotted-source-paragraphs.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False),encoding='utf-8')
    (output/'interknotted-source-paragraphs.txt').write_text('\n'.join(f"{p['anchor']} [{p['style_id'] or 'default'}] {p['text']}" for p in paragraphs),encoding='utf-8')
    print(json.dumps({k:v for k,v in summary.items() if k!='paragraphs'},indent=2,ensure_ascii=False))
