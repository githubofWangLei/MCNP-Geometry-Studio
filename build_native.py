"""Build the optional bundled evaluator using MinGW GCC; no compiler needed at runtime."""
import argparse,hashlib,json,os,shutil,subprocess
from pathlib import Path

def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()

def verify(root):
    source=root/'native'/'csg_eval.c';binary=root/'assets'/'csg_eval.dll'
    metadata=json.loads((root/'assets'/'csg_eval_build.json').read_text())
    if metadata['source_sha256']!=digest(source) or metadata['binary_sha256']!=digest(binary):
        raise RuntimeError('Native evaluator changed; run build_native.py before packaging.')

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--compiler',default=shutil.which('gcc'))
    args=parser.parse_args()
    if not args.compiler:parser.error('Specify --compiler with the path to MinGW gcc.exe')
    root=Path(__file__).resolve().parent;compiler=Path(args.compiler).resolve()
    source=root/'native'/'csg_eval.c';binary=root/'assets'/'csg_eval.dll'
    environment=os.environ.copy();environment['PATH']=str(compiler.parent)+os.pathsep+environment.get('PATH','')
    flags=['-O3','-std=c11','-shared','-static-libgcc']
    subprocess.run([str(compiler),*flags,str(source),'-o',str(binary)],check=True,env=environment)
    version=subprocess.check_output([str(compiler),'--version'],env=environment,text=True).splitlines()[0]
    metadata=dict(source_sha256=digest(source),binary_sha256=digest(binary),compiler=version,flags=flags)
    (root/'assets'/'csg_eval_build.json').write_text(json.dumps(metadata,indent=2),encoding='utf-8')
    verify(root);print('Native evaluator built and verified:',binary.stat().st_size,'bytes')

if __name__=='__main__':main()
