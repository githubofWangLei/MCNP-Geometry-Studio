"""Geometry-family regression fixtures, independent of user files and identifiers."""
def complex_fixture(n=12):
    cells=[];surfaces=[]
    for i in range(n):
        x=10*i;s=3*i+1;cells.append(f'{i+1} 1 -1 (-{s}:-{s+1}) -{s+2}')
        surfaces.extend([f'{s} tz {x} 0 0 2 .6 .8',f'{s+1} s {x+2} 0 0 1',f'{s+2} rpp {x-3.5} {x+3.5} -3.5 3.5 -.5 .5'])
    return 'Torus sphere union cropped by a box\n'+'\n'.join(cells)+'\n\n'+'\n'.join(surfaces)+'\n\nm1 1001 1\nmode n\n'

def nested_fixture():
    cells=['1 1 -1 -1 2','2 2 -2 -3'];surfaces=['1 so 3','2 so 2','3 so 1']
    for i in range(3,29):
        cells.append(f'{i} 3 -1 -{i+1}');x=6+(i-3)*2;surfaces.append(f'{i+1} rpp {x} {x+1} 0 1 0 1')
    return 'Nested shells and visible composite blocks\n'+'\n'.join(cells)+'\n\n'+'\n'.join(surfaces)+'\n\nm1 1001 1\nm2 8016 1\nm3 26056 1\nmode n\n'
