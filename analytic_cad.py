"""Independent CSG -> OCCT boundary representation. No sampled mesh input.

Coordinates stay in cm during construction. Boolean complements are relative
to an explicit finite domain. Quadrics are reduced by symmetric eigensystems;
ellipses/hyperbolas and polynomial Bezier patches retain their exact surfaces.
"""
import math
import numpy as np

class CadError(ValueError):pass

def pnt(v):
    from OCP.gp import gp_Pnt
    return gp_Pnt(*map(float,v))

def empty():
    from OCP.TopoDS import TopoDS_Compound
    from OCP.BRep import BRep_Builder
    shape=TopoDS_Compound();BRep_Builder().MakeCompound(shape);return shape

def solids(shape):
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_SOLID
    from OCP.TopoDS import TopoDS
    it=TopExp_Explorer(shape,TopAbs_SOLID);result=[]
    while it.More():result.append(TopoDS.Solid_s(it.Current()));it.Next()
    return result

def volume(shape):
    from OCP.GProp import GProp_GProps
    from OCP.BRepGProp import BRepGProp
    props=GProp_GProps();BRepGProp.VolumeProperties_s(shape,props,1e-10,True,False);return props.Mass()

def boolean(a,b,op):
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common,BRepAlgoAPI_Cut,BRepAlgoAPI_Fuse
    tool={'and':BRepAlgoAPI_Common,'cut':BRepAlgoAPI_Cut,'or':BRepAlgoAPI_Fuse}[op](a,b)
    tool.SetRunParallel(False);tool.Build()
    if not tool.IsDone():raise CadError('CAD 布尔运算失败：'+op)
    return tool.Shape()

def transform(shape,matrix,offset):
    from OCP.gp import gp_GTrsf,gp_Mat,gp_XYZ,gp_Trsf
    from OCP.BRepBuilderAPI import BRepBuilderAPI_GTransform,BRepBuilderAPI_Transform
    matrix=np.asarray(matrix,float);offset=np.asarray(offset,float)
    if np.array_equal(matrix,np.eye(3)) and np.array_equal(offset,np.zeros(3)):return shape
    gram=matrix.T@matrix
    if np.allclose(gram,np.eye(3)*np.trace(gram)/3,rtol=2e-14,atol=1e-20):
        tr=gp_Trsf();tr.SetValues(*map(float,np.c_[matrix,offset].ravel()));tool=BRepBuilderAPI_Transform(shape,tr,True)
    else:
        tr=gp_GTrsf(gp_Mat(*map(float,matrix.ravel())),gp_XYZ(*map(float,offset)));tool=BRepBuilderAPI_GTransform(shape,tr,True)
    if not tool.IsDone():raise CadError('CAD 仿射变换失败')
    return tool.Shape()

def box(lo,hi):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    return BRepPrimAPI_MakeBox(pnt(lo),pnt(hi)).Shape()

def plane_negative(b,c):
    from OCP.gp import gp_Pln,gp_Dir
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeHalfSpace
    normal=b/np.linalg.norm(b);point=-c*b/(b@b)
    face=BRepBuilderAPI_MakeFace(gp_Pln(pnt(point),gp_Dir(*normal))).Face()
    return BRepPrimAPI_MakeHalfSpace(face,pnt(point-normal)).Solid()

def revolution_profile(curve,t0,t1):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge,BRepBuilderAPI_MakeWire,BRepBuilderAPI_MakeFace
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCP.gp import gp_Ax1,gp_Dir
    start,end=curve.Value(t0),curve.Value(t1)
    wire=BRepBuilderAPI_MakeWire();wire.Add(BRepBuilderAPI_MakeEdge(curve,float(t0),float(t1)).Edge())
    points=[end,pnt([0,0,end.Z()]),pnt([0,0,start.Z()]),start]
    for a,b in zip(points,points[1:]):
        if a.Distance(b)>1e-12:wire.Add(BRepBuilderAPI_MakeEdge(a,b).Edge())
    face=BRepBuilderAPI_MakeFace(wire.Wire()).Face()
    return BRepPrimAPI_MakeRevol(face,gp_Ax1(pnt([0,0,0]),gp_Dir(0,0,1))).Shape()

def radial_hyperboloid(k,zmin,zmax,radius=1.):
    """x²+y²-z² < k, canonical k in {-1,0,1}."""
    from OCP.Geom import Geom_Hyperbola
    from OCP.gp import gp_Ax2,gp_Dir
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone
    if k>0:
        curve=Geom_Hyperbola(gp_Ax2(pnt([0,0,0]),gp_Dir(0,-1,0),gp_Dir(1,0,0)),radius,radius)
        return revolution_profile(curve,math.asinh(zmin/radius),math.asinh(zmax/radius))
    result=[]
    for sign in (1,-1):
        top=max(sign*zmin,sign*zmax)
        if k==0:
            if top>0:
                result.append(BRepPrimAPI_MakeCone(gp_Ax2(pnt([0,0,0]),gp_Dir(0,0,sign)),0.,top,top).Shape())
        elif top>radius:
            curve=Geom_Hyperbola(gp_Ax2(pnt([0,0,0]),gp_Dir(0,sign,0),gp_Dir(0,0,sign)),radius,radius)
            result.append(revolution_profile(curve,0.,math.acosh(top/radius)))
    if not result:return empty()
    return result[0] if len(result)==1 else boolean(*result,'or')

def graph_negative(eigen,linear,constant,axes,domain):
    """Exact quadratic graph in a null eigendirection, made from Bernstein poles."""
    from OCP.TColgp import TColgp_Array2OfPnt
    from OCP.Geom import Geom_BezierSurface
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeHalfSpace
    z=int(np.argmax(abs(linear)*(eigen==0)))
    order=[i for i in range(3) if i!=z]+[z];axes=axes[:,order];eigen=eigen[order];linear=linear[order]
    corners=domain@axes;lo=corners.min(0);hi=corners.max(0);pad=np.maximum(hi-lo,1.)*.1;lo-=pad;hi+=pad
    # Conversion of a quadratic power basis to degree-two Bernstein coefficients.
    def coeff(i):
        a,b=lo[i],hi[i];delta=b-a
        return np.array([eigen[i]*a*a+linear[i]*a,
            eigen[i]*a*a+linear[i]*a+(2*eigen[i]*a+linear[i])*delta/2,
            eigen[i]*b*b+linear[i]*b])
    a,b=coeff(0),coeff(1);poles=TColgp_Array2OfPnt(1,3,1,3)
    for i in range(3):
        for j in range(3):
            poles.SetValue(i+1,j+1,pnt(axes@np.array([lo[0]+(hi[0]-lo[0])*i/2,lo[1]+(hi[1]-lo[1])*j/2,-(a[i]+b[j]+constant)/linear[2]])))
    face=BRepBuilderAPI_MakeFace(Geom_BezierSurface(poles),1e-9).Face()
    x,y=(lo[:2]+hi[:2])/2;z=-(eigen[0]*x*x+eigen[1]*y*y+linear[0]*x+linear[1]*y+constant)/linear[2]
    ref=axes@np.array([x,y,z-np.sign(linear[2])*max(1.,hi[2]-lo[2])])
    return BRepPrimAPI_MakeHalfSpace(face,pnt(ref)).Solid()

class Converter:
    def __init__(self,model,bounds,checkpoint=lambda:None):
        self.model=model;self.bounds=np.asarray(bounds,float);self.checkpoint=checkpoint
        if self.bounds.shape!=(6,) or not np.isfinite(self.bounds).all() or np.any(self.bounds[::2]>=self.bounds[1::2]):raise CadError('CAD 转换需要有效的有限边界（cm）')
        self.world=box(self.bounds[::2],self.bounds[1::2]);self.leaves={}
        self.corners=np.array([[x,y,z] for x in self.bounds[:2] for y in self.bounds[2:4] for z in self.bounds[4:]])

    def quadric_negative(self,q,b,c):
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeSphere,BRepPrimAPI_MakeCylinder
        from OCP.gp import gp_Ax2,gp_Dir
        if not np.any(q):return plane_negative(b,c) if np.any(b) else (self.world if c<0 else empty())
        eig,axes=np.linalg.eigh(q);threshold=max(abs(eig))*1e-13
        nonzero=abs(eig)>threshold
        # Near-degenerate but nonzero terms are never silently discarded.
        residual=q-axes@np.diag(np.where(nonzero,eig,0))@axes.T
        if np.linalg.norm(residual)>max(np.linalg.norm(q)*1e-14,1e-30):raise CadError('近退化二次曲面需要更高条件数处理，未降阶近似')
        eig=np.where(nonzero,eig,0);lin=axes.T@b
        if np.any(abs(lin[~nonzero])>max(np.linalg.norm(b)*1e-13,1e-15)):
            return graph_negative(eig,lin,c,axes,self.corners)
        center=np.zeros(3);center[nonzero]=-lin[nonzero]/(2*eig[nonzero]);constant=c+lin@center+np.sum(eig*center**2);offset=axes@center
        positive=np.flatnonzero(eig>0);negative=np.flatnonzero(eig<0);rank=int(sum(nonzero))
        if len(negative)>len(positive):return boolean(self.world,self.quadric_negative(-q,-b,-c),'cut')
        if not len(negative):
            if constant>=0:return empty()
            scales=np.ones(3);scales[nonzero]=np.sqrt(-constant/eig[nonzero])
            if rank==3:return transform(BRepPrimAPI_MakeSphere(1.).Shape(),axes@np.diag(scales),offset)
            if rank==2:
                order=list(positive)+list(np.flatnonzero(~nonzero));matrix=axes[:,order]@np.diag(scales[order])
                local=(self.corners-offset)@np.linalg.inv(matrix).T;low=local[:,2].min()-1;high=local[:,2].max()+1
                return transform(BRepPrimAPI_MakeCylinder(gp_Ax2(pnt([0,0,low]),gp_Dir(0,0,1)),1.,high-low).Shape(),matrix,offset)
            # Rank one: slab between a pair of parallel planes.
            i=positive[0];normal=axes[:,i];radius=scales[i];mid=normal@offset
            return boolean(boolean(self.world,plane_negative(normal,-mid-radius),'and'),plane_negative(-normal,mid-radius),'and')
        if rank==3:
            order=list(positive)+list(negative);scale=math.sqrt(max(abs(eig)))
            matrix=axes[:,order]@np.diag(scale/np.sqrt(abs(eig[order])))
            local=(self.corners-offset)@np.linalg.inv(matrix).T
            shape=radial_hyperboloid(-np.sign(constant),local[:,2].min()-1,local[:,2].max()+1,math.sqrt(abs(constant))/scale if constant else 1.)
            return transform(shape,matrix,offset)
        # Rank-two hyperbolic cylinders are extrusions of exact conic profiles.
        return self.hyperbolic_cylinder(eig,axes,constant,offset)

    def hyperbolic_cylinder(self,eig,axes,constant,offset):
        from OCP.Geom import Geom_Hyperbola
        from OCP.gp import gp_Ax2,gp_Dir,gp_Vec
        from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge,BRepBuilderAPI_MakeWire,BRepBuilderAPI_MakeFace
        from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
        order=[int(np.argmax(eig)),int(np.argmin(eig)),int(np.argmin(abs(eig)))];scale=math.sqrt(abs(constant)) if constant else math.sqrt(max(abs(eig)))
        factors=[scale/math.sqrt(eig[order[0]]),scale/math.sqrt(-eig[order[1]]),1.]
        matrix=axes[:,order]@np.diag(factors);local=(self.corners-offset)@np.linalg.inv(matrix).T
        extent=max(abs(local[:,1]))+2;zlo=local[:,2].min()-1;zhi=local[:,2].max()+1
        # Build a right-half profile and reflect it to include both x signs.
        profiles=[]
        ranges=[(-extent,extent)] if constant<0 else [(1 if constant else 0,extent),(-extent,-1 if constant else 0)]
        for y0,y1 in ranges:
            if y0>=y1:continue
            if constant<0:
                curve=Geom_Hyperbola(gp_Ax2(pnt([0,0,zlo]),gp_Dir(0,0,1),gp_Dir(1,0,0)),1.,1.);t0,t1=math.asinh(y0),math.asinh(y1)
            elif constant>0:
                sign=1 if y0>0 else -1
                curve=Geom_Hyperbola(gp_Ax2(pnt([0,0,zlo]),gp_Dir(0,0,-sign),gp_Dir(0,sign,0)),1.,1.)
                t0,t1=0.,math.acosh(extent)
            else:curve=None
            wire=BRepBuilderAPI_MakeWire()
            if curve is not None:
                wire.Add(BRepBuilderAPI_MakeEdge(curve,t0,t1).Edge());a=curve.Value(t0);b=curve.Value(t1)
            else:
                a=pnt([abs(y0),y0,zlo]);b=pnt([abs(y1),y1,zlo]);wire.Add(BRepBuilderAPI_MakeEdge(a,b).Edge())
            points=[b,pnt([0,b.Y(),zlo]),pnt([0,a.Y(),zlo]),a]
            for p,r in zip(points,points[1:]):
                if p.Distance(r)>1e-12:wire.Add(BRepBuilderAPI_MakeEdge(p,r).Edge())
            half=BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(wire.Wire()).Face(),gp_Vec(0,0,zhi-zlo)).Shape()
            profiles.append(boolean(half,transform(half,np.diag([-1,1,1]),[0,0,0]),'or'))
        result=profiles[0] if profiles else empty()
        for other in profiles[1:]:result=boolean(result,other,'or')
        return transform(result,matrix,offset)

    def leaf(self,program,index,negative):
        self.checkpoint();q,b,c=program.polys[index];o=program.origin
        b_world=b-2*q@o;c_world=c+o@q@o-b@o
        torus=program.nonlinear.get(index)
        key=(q.tobytes(),b_world.tobytes(),float(c_world),negative)
        if torus is not None:key=('torus',torus.kind,torus.values.tobytes(),torus.matrix.tobytes(),negative)
        if key in self.leaves:return self.leaves[key]
        primitive=getattr(program,'analytic_primitives',{}).get(index)
        if primitive and primitive['kind']=='cone':
            from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone
            from OCP.gp import gp_Ax2,gp_Dir
            center=primitive['center'];axis=primitive['axis'];t=(self.corners-center)@axis;parts=[]
            for sign in (1,-1):
                height=max(0,float(np.max(t*sign)))+1
                parts.append(BRepPrimAPI_MakeCone(gp_Ax2(pnt(center),gp_Dir(*(axis*sign))),0.,height*primitive['slope'],height).Shape())
            inside=boolean(parts[0],parts[1],'or')
        elif torus is None:inside=self.quadric_negative(q,b_world,c_world)
        else:
            from OCP.BRepPrimAPI import BRepPrimAPI_MakeTorus
            major,axial,radial=torus.values[3:]
            if major<0 or min(axial,radial)<=0:raise CadError('环面参数无效')
            axis=np.eye(3)[torus.axis];u=np.eye(3)[torus.radial[0]];v=np.cross(axis,u)
            basis=np.column_stack([u,v,axis]);matrix=torus.matrix[:3,:3]@basis@np.diag([1,1,axial/radial])
            offset=torus.matrix[:3,:3]@torus.values[:3]+torus.matrix[:3,3]
            if major>radial:primitive=BRepPrimAPI_MakeTorus(float(major),float(radial)).Shape()
            else:
                # Trim the meridian at rho=0 before revolution. This preserves
                # MCNP's nonnegative radial distance for spindle/horn tori.
                from OCP.Geom import Geom_Circle
                from OCP.gp import gp_Ax2,gp_Dir
                curve=Geom_Circle(gp_Ax2(pnt([major,0,0]),gp_Dir(0,-1,0),gp_Dir(1,0,0)),float(radial))
                angle=math.acos(-major/radial);primitive=revolution_profile(curve,-angle,angle)
            inside=transform(primitive,matrix,offset)
        result=boolean(self.world,inside,'and' if negative else 'cut');self.leaves[key]=result
        return result

    def convert(self,cid,_local=False):
        if not _local:
            from advanced import local_domain
            domain,_,_=local_domain(self.model,cid,self.bounds)
            if domain is not None:
                lo,hi=domain;pad=np.maximum((hi-lo)*.05,1e-4)
                lo=np.maximum(lo-pad,self.bounds[::2]);hi=np.minimum(hi+pad,self.bounds[1::2])
                local=np.column_stack([lo,hi]).ravel()
                if np.all(lo<hi) and not np.array_equal(local,self.bounds):
                    return Converter(self.model,local,self.checkpoint).convert(cid,True)
        from adaptive_mesh import FieldProgram
        from OCP.BRepCheck import BRepCheck_Analyzer
        program=FieldProgram(self.model,cid,np.mean(self.bounds.reshape(3,2),axis=1));cache={}
        def walk(index,invert=False):
            self.checkpoint();key=index,invert
            if key in cache:return cache[key]
            op,a,b=program.nodes[index]
            if op=='leaf':result=self.leaf(program,a,invert)
            elif op=='neg':result=walk(a,not invert)
            else:result=boolean(walk(a,invert),walk(b,invert),'and' if ((op=='min')!=invert) else 'or')
            cache[key]=result;return result
        shape=walk(program.root)
        if not BRepCheck_Analyzer(shape).IsValid():raise CadError(f'栅元 {cid} 的 CAD 拓扑无效，未导出')
        if solids(shape) and volume(shape)<=0:raise CadError(f'栅元 {cid} 的 CAD 体积无效，未导出')
        return shape

def contains(shape,points,tolerance=1e-8):
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.TopAbs import TopAbs_IN,TopAbs_ON
    result=np.zeros(len(points),bool)
    for solid in solids(shape):
        classifier=BRepClass3d_SolidClassifier(solid)
        for i,p in enumerate(points):
            if result[i]:continue
            classifier.Perform(pnt(p),tolerance);result[i]=classifier.State() in (TopAbs_IN,TopAbs_ON)
    return result
