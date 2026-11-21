import hashlib,json,sys,zipfile
from pathlib import Path
from lxml import etree
path=Path(sys.argv[1]); original=path.read_bytes(); ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main'}
parser=etree.XMLParser(resolve_entities=False,no_network=True,load_dtd=False)
def extract_text(paragraph):
    output=[]
    for node in paragraph.iter():
        if not isinstance(node.tag,str): continue
        q=etree.QName(node)
        if q.namespace!=ns['w']: continue
        if q.localname in ('t','delText'): output.append(node.text or '')
        elif q.localname=='tab': output.append('\t')
        elif q.localname in ('br','cr'): output.append('\n')
    return ''.join(output)
with zipfile.ZipFile(path) as archive:
    root=etree.fromstring(archive.read('word/document.xml'),parser)
    body=root.find('w:body',ns)
    paragraphs=[extract_text(p) for p in body.findall('.//w:p',ns)]
    auxiliary=[]
    for name in sorted(archive.namelist()):
        if name.startswith(('word/header','word/footer')) and name.endswith('.xml'):
            part=etree.fromstring(archive.read(name),parser)
            ps=[extract_text(p) for p in part.findall('.//w:p',ns)]
            fields=[n.text or '' for n in part.findall('.//w:instrText',ns)]
            auxiliary.append({'part':name,'paragraphs':ps,'field_instructions':fields})
    result={'method':'Python zipfile + lxml; independently traversed original WordprocessingML body paragraphs','original_sha256':hashlib.sha256(original).hexdigest(),'original_byte_length':len(original),'paragraphs':paragraphs,'body_joined_sha256':hashlib.sha256('\n\n'.join(paragraphs).encode()).hexdigest(),'auxiliary':auxiliary,'structure_counts':{key:len(root.findall(query,ns)) for key,query in {'tables':'.//w:tbl','insertions':'.//w:ins','deletions':'.//w:del','drawings':'.//w:drawing','text_boxes':'.//w:txbxContent','comments':'.//w:commentReference'}.items()}}
print(json.dumps(result,ensure_ascii=False))
