"""Independent, geometry-free material card reader with source locations."""
import re
import math
from geometry import number

HEADER=re.compile(r'^(m|mt|mx)(\d+)(?::[^\s]+)?(?:\s|$)',re.I)

def material_records(source):
    records=[];current=None;amp=False;comments=[]
    for line,raw in enumerate(source.lstrip('\ufeff').splitlines(),1):
        raw=raw.expandtabs(8)
        if re.match(r'^\s{0,4}[cC](?:\s|$)',raw) or raw.lstrip().startswith('$'):
            comments.append(raw);continue
        code=raw.split('$',1)[0].rstrip();match=HEADER.match(code.lstrip())
        if match and not amp:
            current=dict(kind=match[1].lower(),id=int(match[2]),line=line,card=code.strip().removesuffix('&').rstrip())
            current['comments']=list(comments);comments=[]
            if '$' in raw:current['comments'].append('c '+raw.split('$',1)[1])
            records.append(current)
        elif current is not None and code.strip() and (amp or raw[:5].isspace()):
            current['card']+=' '+code.strip().removesuffix('&').rstrip()
            current['comments'].extend(comments);comments=[]
            if '$' in raw:current['comments'].append('c '+raw.split('$',1)[1])
        else:
            current=None
            if code.strip():comments=[]
        amp=bool(current is not None and code.endswith('&'))
    return records

def comment_densities(comments):
    """Only explicit density + units, never composition or volume fractions."""
    result=[]
    label=r'(?:mass\s+density|density|质量密度|材料密度|密度)'
    unit=r'(g\s*/\s*(?:cc|cm\^?3|cm³)|kg\s*/\s*m\^?3)'
    numeric=r'([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eEdD][+-]?\d+)?)'
    pattern=label+r'\s*[\[(]?\s*'+unit+r'\s*[\])]?\s*(?:[:=：]|-)?\s*'+numeric
    for line in comments:
        match=re.search(pattern,line,re.I)
        if match:units,raw=match[1],match[2]
        else:
            match=re.search(label+r'\s*[:=：]?\s*'+numeric+r'\s*'+unit,line,re.I)
            if not match:continue
            raw,units=match[1],match[2]
        value=abs(number(raw));value=value/1000 if units.lower().startswith('kg') else value
        if math.isfinite(value) and value>0 and not any(p['raw']==f'{-value:.15g}' for p in result):
            result.append(dict(raw=f'{-value:.15g}',cells=0,text=f'{value:.15g} g/cm³',origin='注释（待用户核对）',evidence=line))
    return result

def material_density_cells(source):
    from types import SimpleNamespace
    from mcnp_syntax import scan_cards,resolve_like
    cells={}
    try:
        _,cards=scan_cards(source)
        cards=[r for r in cards if r[0]!=0 or re.match(r'^\d+\s+(?:\d+|like)\b',r[2],re.I)]
        cards=resolve_like(cards)
    except (ValueError,KeyError,RecursionError):return cells
    for section,line,card in cards:
        if section:continue
        tokens=card.split()
        try:
            cid=int(tokens[0]);mid=int(tokens[1]);rho=tokens[2] if mid else ''
            if mid:number(rho)
            cells[cid]=SimpleNamespace(material=mid,density=rho)
        except (ValueError,IndexError):continue
    return cells

def decode_material_file(raw):
    if raw.startswith((b'\xff\xfe',b'\xfe\xff')):return raw.decode('utf-16')
    if b'\x00' in raw:raise ValueError('文件含二进制空字符，请选择 MCNP 文本文件。')
    try:return raw.decode('utf-8-sig')
    except UnicodeDecodeError:return raw.decode('gb18030')

def validate_material(record):
    tokens=record['card'].split()[1:];count=0;i=0
    while i<len(tokens):
        if '=' in tokens[i] or (i+1<len(tokens) and tokens[i+1].startswith('=')):break
        if not re.fullmatch(r'\d+(?:\.[\w]+)?',tokens[i]) or i+1>=len(tokens):
            raise ValueError(f"第 {record['line']} 行 M{record['id']}：核素与配比未成对，位置 {tokens[i]!r}")
        try:value=number(tokens[i+1])
        except ValueError:raise ValueError(f"第 {record['line']} 行 M{record['id']}：配比 {tokens[i+1]!r} 不是数值") from None
        if not math.isfinite(value):raise ValueError(f"第 {record['line']} 行 M{record['id']}：配比必须为有限数值")
        count+=1;i+=2
    if count==0:raise ValueError(f"第 {record['line']} 行 M{record['id']}：没有核素组成")
