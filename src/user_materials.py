"""Persistent user-owned material definitions; bundled recipes remain read-only."""
import json,uuid,math,re,os,tempfile
from pathlib import Path
from diagnostics import ROOT
from geometry import number
from material_cards import material_records,validate_material,HEADER

def path():return ROOT/'user_materials.json'
def load():
    p=path()
    if not p.exists():return []
    data=json.loads(p.read_text(encoding='utf-8'))
    if data.get('format')!='MCNPUserMaterials' or data.get('version')!=1:raise ValueError('自定义材料库格式不支持；原文件已保留')
    rows=data['materials']
    if not isinstance(rows,list):raise ValueError('自定义材料库列表无效；原文件已保留')
    for r in rows:
        if not isinstance(r,dict) or not all(isinstance(r.get(k),str) for k in ('id','name','source','density')):raise ValueError('自定义材料条目无效；原文件已保留')
        validate(r['name'],r['source'],r['density'])
    return rows

def validate(name,source,density=''):
    if not name.strip() or '\n' in name or '\r' in name:raise ValueError('请填写单行材料名称')
    records=material_records(source);main=[r for r in records if r['kind']=='m']
    if len(main)!=1 or main[0]['id']<=0:raise ValueError('请填写且仅填写一张 M 材料卡，可附同编号 MT/MX 卡')
    validate_material(main[0]);mid=main[0]['id']
    if any(r['id']!=mid for r in records):raise ValueError('关联卡的材料编号必须与 M 卡一致')
    active=False;amp=False
    for line in source.splitlines():
        raw=line.expandtabs(8);code=raw.split('$',1)[0].rstrip()
        if not code.strip() or re.match(r'^\s{0,4}c(?:\s|$)',raw,re.I) or raw.lstrip().startswith('$'):continue
        if HEADER.match(code.lstrip()):active=True
        elif not (active and (amp or raw[:5].isspace())):raise ValueError('这里只允许材料卡、续行及注释，不允许栅元或其他数据卡')
        amp=code.endswith('&')
    if density:
        value=number(density)
        if not math.isfinite(value) or value==0:raise ValueError('非真空材料密度必须为有限非零数值')
    return records

def save(name,source,density='',origin='自定义'):
    validate(name,source,density)
    from PySide6.QtCore import QLockFile
    p=path();p.parent.mkdir(parents=True,exist_ok=True);lock=QLockFile(str(p)+'.lock')
    if not lock.tryLock(3000):raise ValueError('材料库正由其他窗口保存，请稍后重试')
    try:
        rows=load();names={r['name'] for r in rows};base=name.strip();name=base;i=2
        while name in names:name=f'{base} ({i})';i+=1
        record=dict(id=uuid.uuid4().hex,name=name,source=source,density=density,origin=origin)
        rows.append(record);fd,temporary=tempfile.mkstemp(prefix='.materials-',suffix='.json',dir=p.parent)
        try:
            with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(dict(format='MCNPUserMaterials',version=1,materials=rows),f,ensure_ascii=False,indent=2)
            os.replace(temporary,p)
        finally:Path(temporary).unlink(missing_ok=True)
        return record
    finally:lock.unlock()

def use(window,record,name=None):
    name=name or record['name'];validate(name,record['source'],record['density'])
    prefix='c Material name: '+name+'\n'
    if record['density'] and number(record['density'])<0:prefix+=f'c mass density [g/cc] - {abs(number(record["density"])):.15g}\n'
    source=re.sub(r'^([ \t]*[mM]\d+\b)',lambda m:prefix+m[1],record['source'],count=1,flags=re.M)
    fd,file=tempfile.mkstemp(suffix='.i')
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:f.write(source)
        planned=window.import_material_path(file,origin='自定义材料库 / '+record['name'])
    finally:Path(file).unlink(missing_ok=True)
    mid=planned[0]['new'];profile=window._catalog_profiles[mid];profile['name']=name
    if record['density']:
        from material_library import density_label
        profile['densities']=[dict(raw=record['density'],cells=0,text=density_label(record['density']),origin='自定义材料库')]
    window.populate_material_library();window.show_material_info(window.material_library_rows[mid]);return mid
