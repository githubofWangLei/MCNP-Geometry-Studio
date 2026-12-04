from v29_fixtures import complex_fixture


def grid_fixture(n=3000):
    cells=[];surfaces=[]
    for i in range(n):
        x=(i%40)*2;y=(i//40)*2;cells.append(f'{i+1} {1+i%2} -1 -{i+1}')
        surfaces.append(f'{i+1} rpp {x} {x+1} {y} {y+1} 0 1')
    cells.append(f'{n+1} 3 -2 -{n+1}');surfaces.append(f'{n+1} s 10 -5 0 2')
    return 'Generated 3000 boxes and sphere\n'+'\n'.join(cells)+'\n\n'+'\n'.join(surfaces)+'\n\nm1 3001 1\nm2 8016 1\nm3 26056 1\nmode n\n'

def mixed_fixture():
    a,b,c=complex_fixture(12).split('\n\n')
    for i in range(200):
        cid=500+i;x=i*2
        a+=f'\n{cid} 2 -2 -{cid}';b+=f'\n{cid} rpp {x} {x+1} 10 11 0 1'
    return a+'\n\n'+b+'\n\n'+c+'\nm2 8016 1\n'

def repeated_clipped_fixture(copies=12):
    cells=[];surfaces=[]
    for i in range(copies):
        x=i*10;lo=0 if i%2 else -4
        rotation=' 0 -1 0 1 0 0 0 0 1' if i%3==1 else ''
        cells.append(f'{i+1} 0 -{i+1} fill=7 ({x} 0 0{rotation})')
        surfaces.append(f'{i+1} rpp {x+lo} {x+4} -4 4 -2 2')
    cells+=['900 0 -1003 u=7 fill=8 (0 .1 0)',
            '901 1 -1 (-1001:-1002) -1003 u=8','902 2 -2 -1004 u=8']
    surfaces+=['1001 tz 0 0 0 2 .6 .8','1002 s 2 0 0 1',
               '1003 rpp -3.5 3.5 -3.5 3.5 -.5 .5','1004 rpp -.2 .2 -.2 .2 -.2 .2']
    return 'Repeated nested, rotated and parent-clipped cells\n'+'\n'.join(cells)+'\n\n'+'\n'.join(surfaces)+'\n\nm1 1001 1\nm2 8016 1\n'

def plane_fixture():return grid_fixture(600)
