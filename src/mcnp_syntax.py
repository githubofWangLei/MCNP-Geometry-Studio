"""MCNP logical cards and common shorthand; source text remains untouched."""
import re
from geometry import GeometryError,number

PARAM=re.compile(r'(?i)(?<![\w.])\*?(?:imp(?::[a-z,]+)?|u|fill|lat|trcl|mat|rho|vol|tmp|pwt|ext|fcl|wwn|dxc|nonu|pd|elpt|cosy|bflcl|unc|uran)(?=\s|=|\()')
def parameters(text):
    matches=list(PARAM.finditer(text));result={}
    for i,m in enumerate(matches):
        key=m.group().lower();value=text[m.end():matches[i+1].start() if i+1<len(matches) else len(text)].strip().lstrip('=').strip()
        result[key]=value
    return result

def scan_cards(text):
    lines=text.lstrip('\ufeff').splitlines()
    if not lines:raise GeometryError('输入为空')
    begin=0
    if lines[0].strip().lower().startswith('message:'):
        while begin<len(lines) and lines[begin].strip():begin+=1
        while begin<len(lines) and not lines[begin].strip():begin+=1
    if begin>=len(lines):raise GeometryError('缺少标题和栅元卡')
    title=lines[begin];section=0;current='';start=0;amp=False;cards=[]
    for n,raw in enumerate(lines[begin+1:],begin+2):
        raw=raw.expandtabs(8)
        if re.match(r'^\s{0,4}[cC](?:\s|$)',raw) or raw.lstrip().startswith('$'):continue
        line=raw.split('$',1)[0].rstrip()
        if not line.strip():
            if current:cards.append((section,start,current.strip()));current='';section=min(section+1,2)
            amp=False;continue
        if current and not (amp or line[:5].isspace()):cards.append((section,start,current.strip()));current=''
        if not current:start=n
        amp=line.endswith('&');current+=' '+line.removesuffix('&').strip()
    if current:cards.append((section,start,current.strip()))
    return title,cards

def expand_numbers(tokens,default=None):
    out=[];tokens=list(tokens)
    for i,t in enumerate(tokens):
        match=re.fullmatch(r'(\d*)([rji])',t,re.I)
        if match:
            count=int(match[1] or 1);op=match[2].lower()
            if op=='j':out.extend([default]*count)
            elif op=='r':
                if not out:raise GeometryError('R 简写前缺少数值')
                out.extend([out[-1]]*count)
            else:
                if not out or i+1==len(tokens):raise GeometryError('I 插值简写缺少两端数值')
                a=number(str(out[-1]));b=number(tokens[i+1]);out.extend(str(a+(b-a)*k/(count+1)) for k in range(1,count+1))
        elif re.fullmatch(r'[+-]?[\d.]+(?:e[+-]?\d+)?m',t,re.I):
            if not out:raise GeometryError('M 简写前缺少数值')
            out.append(str(number(str(out[-1]))*number(t[:-1])))
        else:out.append(t)
        if len(out)>2000000:raise GeometryError('输入简写展开超过 200 万项，请缩小晶格范围')
    return out

def resolve_like(cards):
    originals={int(card.split()[0]):card for sec,_,card in cards if sec==0 and card.split()[0].isdigit()};memo={}
    def resolve(cid,stack=()):
        if cid in memo:return memo[cid]
        if cid in stack:raise GeometryError('LIKE/BUT 循环引用：'+str(stack+(cid,)))
        card=originals[cid];t=card.split()
        if len(t)<2 or t[1].lower()!='like':memo[cid]=card;return card
        if len(t)<5 or t[3].lower()!='but':raise GeometryError(f'栅元 {cid} 的 LIKE/BUT 格式错误')
        if int(t[2]) not in originals:raise GeometryError(f'LIKE 引用了不存在的栅元 {t[2]}')
        base=resolve(int(t[2]),stack+(cid,)).split();oldmat=int(base[1]);offset=2 if oldmat==0 else 3
        rest=' '.join(base[offset:]);m=PARAM.search(rest);expr=rest[:m.start()].strip() if m else rest;params=parameters(rest[m.start():]) if m else {}
        updates=parameters(' '.join(t[4:]));mat=int(updates.pop('mat',oldmat));rho=updates.pop('rho',base[2] if oldmat else '')
        for key,value in updates.items():
            params.pop(key.lstrip('*'),None);params.pop('*'+key.lstrip('*'),None);params[key]=value
        if mat and not rho:raise GeometryError(f'LIKE 栅元 {cid} 指定非真空材料时缺少 RHO')
        answer=f'{cid} {mat} '+(str(rho)+' ' if mat else '')+expr+' '+' '.join(k+'='+v for k,v in params.items());memo[cid]=answer;return answer
    return [(sec,line,resolve(int(card.split()[0])) if sec==0 and card.split()[0].isdigit() else card) for sec,line,card in cards]
