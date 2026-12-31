"""Software thumbnails for the local library. No GPU or active viewport required."""
import numpy as np
from math import sin,cos,radians
if __package__:
    from .formats import png
else:
    from formats import png

def small(pixels, palette):
    h,w=pixels.shape[:2]
    scale=min(1.,176/max(w,h))
    rows=np.linspace(0,h-1,max(1,round(h*scale))).astype(int)
    cols=np.linspace(0,w-1,max(1,round(w*scale))).astype(int)
    return png(pixels[rows[:,None],cols],palette)

def model(points,polys,images,rotation,character,view=None):
    # Front three-quarter orthographic view, with a CPU depth buffer.
    scale=2 if view else 1
    side=176*scale
    margin=7*scale
    yaw=.13 if character else .22
    pitch=.06 if character else .21
    roll=0
    if view:
        yaw,pitch,roll=map(radians,view)
    right=np.array([cos(yaw),sin(yaw),0])
    eye=np.array([sin(yaw)*cos(pitch),-cos(yaw)*cos(pitch),sin(pitch)])
    down=np.cross(right,eye)
    axes=np.stack([right*cos(roll)-down*sin(roll),right*sin(roll)+down*cos(roll),eye],axis=1)
    xyz=np.array(points)@np.array(rotation).T@axes
    xyz-=(xyz.max(axis=0)+xyz.min(axis=0))/2
    xyz*=(side-2*margin)/max(.00001,np.ptp(xyz,axis=0)[:2].max())
    xyz[:,:2]+=side/2
    depth=np.full((side,side),-np.inf)
    frame=np.zeros((side,side,4),np.uint8)
    for indices,key,uv in polys:
        for i in range(1,len(indices)-1):
            a,b,c=xyz[[indices[0],indices[i],indices[i+1]]]
            u,v=b-a,c-a
            det=u[0]*v[1]-u[1]*v[0]
            if abs(det)<.001:
                continue
            x0,y0=np.ceil(np.minimum(np.minimum(a,b),c)[:2]).astype(int)
            x1,y1=np.floor(np.maximum(np.maximum(a,b),c)[:2]).astype(int)
            if x1<x0 or y1<y0:
                continue
            x=np.arange(x0,x1+1)-a[0]
            y=np.arange(y0,y1+1)[:,None]-a[1]
            s=(x*v[1]-y*v[0])/det
            t=(y*u[0]-x*u[1])/det
            z=a[2]+s*u[2]+t*v[2]
            prev=depth[y0:y1+1,x0:x1+1]
            mask=(s>=-1e-6)&(t>=-1e-6)&(s+t<=1.000001)&(z>prev)
            if not mask.any():
                continue
            prev[mask]=z[mask]
            if isinstance(key,str):
                im=images[key]
                h,w=im.shape[:2]
                origin=np.asarray(uv[0])
                coords=origin+s[mask,None]*(uv[i]-origin)+t[mask,None]*(uv[i+1]-origin)
                colors=im[np.clip(((1-coords[:,1])*h).astype(int),0,h-1),
                          np.clip((coords[:,0]*w).astype(int),0,w-1)]
            else:
                colors=np.array([key>>16,(key>>8)&255,key&255])
            n=np.cross(u,v)
            value=.69+.31*abs(n@[.31,.45,-.84])/np.linalg.norm(n)
            target=frame[y0:y1+1,x0:x1+1]
            target[mask,:3]=np.clip(colors*value,0,255)
            target[mask,3]=255
    if scale==2:
        # Keep thin blades legible. Average coverage separately so transparent
        # pixels don't darken the edges of the silhouette.
        samples=frame.reshape(176,2,176,2,4).sum(axis=(1,3),dtype=np.uint16)
        coverage=samples[:,:,3:]//255
        frame=np.empty((176,176,4),np.uint8)
        # Lift shadow detail on dark metal against Blender's dark sidebar.
        rgb=samples[:,:,:3]//np.maximum(1,coverage)
        frame[:,:,:3]=np.rint(255*(rgb/255.)**.72)
        frame[:,:,3]=(samples[:,:,3]+2)//4
    return png(frame)
