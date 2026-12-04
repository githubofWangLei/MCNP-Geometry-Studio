"""Material recipes and explicit local cross-section catalogs, no suffix guesses."""
from pathlib import Path
import json,re,math,xml.etree.ElementTree as ET

def database():return json.loads((Path(__file__).parent/'assets/builtin_materials.json').read_text(encoding='utf-8'))

def read_index(path):
    path=Path(path);text=path.read_text(encoding='utf-8-sig',errors='replace')
    if path.suffix.lower()=='.xml':
        root=ET.fromstring(text);nuclides=sorted({n for item in root.findall('library') if item.get('type')=='neutron' for n in item.get('materials','').split()})
        return dict(kind='OpenMC HDF5',nuclides=nuclides,path=str(path),tables={})
    tables={};active=False;directory=path.parent;pending=''
    for line in text.splitlines():
        line=line.strip()
        if line.lower().startswith('datapath='):
            base=Path(line.split('=',1)[1].strip());directory=base if base.is_absolute() else path.parent/base
        if line.lower()=='directory':active=True;continue
        if not active:continue
        pending+=line.removesuffix('+')+' '
        if line.endswith('+'):continue
        tokens=pending.split();pending=''
        if len(tokens)<7 or not re.fullmatch(r'\d+\.\d+c',tokens[0],re.I):continue
        file=Path(tokens[2]);file=file if file.is_absolute() else directory/file
        tables[tokens[0].lower()]=dict(file=str(file),exists=file.is_file(),temperature_mev=tokens[9] if len(tokens)>9 else '')
    if not tables:raise ValueError('未找到 xsdir directory 段中的连续能中子 .c 表；OpenMC 请选 cross_sections.xml。')
    return dict(kind='MCNP ACE',tables=tables,path=str(path))

def recipe_card(name,density,elements,mid,profile=None,suffix='',reference=''):
    if not name.strip() or '\n' in name or '\r' in name:raise ValueError('请输入单行材料名称')
    if not math.isfinite(density) or density<=0:raise ValueError('密度必须为正数，单位 g/cm³')
    if not elements or any(not math.isfinite(v) or v<=0 for v in elements.values()):raise ValueError('元素质量份额必须为正数')
    db=database();total=sum(elements.values());fractions={};missing=[]
    for symbol,weight in elements.items():
        if symbol not in db['isotopes']:raise ValueError('内置天然同位素数据未收录元素 '+symbol)
        isotopes=db['isotopes'][symbol];normal=sum(i['abundance']*i['mass'] for i in isotopes)
        for isotope in isotopes:
            if isotope['abundance']<=0:continue
            zaid=str(isotope['zaid']);fraction=(weight/total)*isotope['abundance']*isotope['mass']/normal
            fractions[zaid]=fraction
    if profile:
        index=read_index(profile['path'])
        if index['kind']!='MCNP ACE':raise ValueError('OpenMC HDF5 索引只用于核素覆盖参考，不能作为 MCNP ACE 后缀。请选择 xsdir 或无后缀几何用途。')
        if not re.fullmatch(r'\d+c',suffix):raise ValueError('请选择 xsdir 中实际存在的后缀')
        for zaid in fractions:
            entry=index['tables'].get(zaid+'.'+suffix)
            if entry is None or not entry['exists']:missing.append(zaid+'.'+suffix)
        if missing:raise ValueError('所选版本/后缀缺少核素或 ACE 文件不可访问：'+', '.join(missing)+'。未自动替代核素或换库。')
    comments=[f'c Material name: {name}',f'c mass density [g/cc] - {density:.15g}','c recipe source: '+reference,
              'c natural isotope data: OpenMC abundance / AME2020 mass',
              'c cross sections: '+(profile['family']+' '+profile['version']+' / '+suffix+' / local xsdir coverage checked' if profile else 'unspecified; geometry use; select transport data before MCNP run'),
              'c thermal S(a,b): not assigned; configure for temperature and material before thermal transport']
    lines=comments+[f'M{mid}']+[f'     {z}'+('.'+suffix if profile else '')+f' {-v:.15g}' for z,v in sorted(fractions.items(),key=lambda p:int(p[0]))]
    return '\n'.join(lines)+'\n'
