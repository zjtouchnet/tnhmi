"""TN Blender mechanical parts. This module is embedded as source in a reviewed job."""
import math
import bpy
from mathutils import Vector


def _axis(axis):
    if isinstance(axis, str):
        axis = {"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1)}[axis.upper()]
    v = Vector(axis)
    if len(v) != 3 or not v.length > 1e-7:
        raise ValueError("Nonzero three-dimensional axis required")
    return v.normalized()


def _orient(axis):
    return Vector((0, 0, 1)).rotation_difference(_axis(axis))


def _positive(*values):
    if not all(math.isfinite(v) and v > 0 for v in values):
        raise ValueError(f"Expected positive dimensions, got {values}")


def _brushed_normal(material, shader):
    """Bake periodic microgrooves to one tiny embedded tangent-space tile."""
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    size = 128
    image = bpy.data.images.new("TN_Brush", width=size, height=size, alpha=False)
    image.colorspace_settings.name = "Non-Color"
    pixels = []
    for y in range(size):
        # Grazing highlights in the runtime amplify periodic grooves on tanks.
        slope = .023 * math.sin(2*math.pi*27*y/size) + .009 * math.cos(2*math.pi*49*y/size)
        pixels.extend([.5, .5+.5*slope, .5+.5*math.sqrt(1-slope*slope), 1.] * size)
    image.pixels.foreach_set(pixels)
    image.update()
    image.pack()
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = image
    normal = nodes.new("ShaderNodeNormalMap")
    links.new(texture.outputs["Color"], normal.inputs["Color"])
    links.new(normal.outputs["Normal"], shader.inputs["Normal"])


class IndustrialParts:
    palette = {
        "steel": ("94A5B3", .63, .30), "chrome": ("DAE5EA", .78, .19),
        "aluminum": ("B8C6CB", .48, .36), "dark": ("303E4B", .34, .37),
        "rubber": ("1E252D", .02, .67), "blue": ("1376C1", .22, .29),
        "navy": ("254563", .30, .32), "ivory": ("E0E6E7", .15, .32),
        "orange": ("F5821D", .19, .31), "yellow": ("FFBC21", .17, .32),
        "red": ("CB3D29", .2, .3), "teal": ("008BA2", .24, .32),
        "copper": ("D8844C", .62, .27),
    }

    def __init__(self):
        self.materials = {}
        self.created = {}

    def _register(self, obj, name):
        if name in self.created or obj.name != name:
            raise ValueError(f"Choose a unique short part name: {name}")
        self.created[name] = obj

    def material(self, name):
        if isinstance(name, bpy.types.Material):
            return name
        if name not in self.materials:
            code, metal, rough = self.palette.get(name, (name.removeprefix("#"), .18, .34))
            if len(code) != 6:
                raise ValueError(f"Unknown kit material {name}")
            rgb = [int(code[i:i+2], 16)/255 for i in (0, 2, 4)]
            rgba = [c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4 for c in rgb]+[1.]
            m = bpy.data.materials.new("TN_"+name)
            if not m.use_nodes:
                m.use_nodes = True
            m.diffuse_color = rgba
            m.metallic = metal
            m.roughness = rough
            shader = m.node_tree.nodes.get("Principled BSDF")
            shader.inputs["Base Color"].default_value = rgba
            shader.inputs["Metallic"].default_value = metal
            shader.inputs["Roughness"].default_value = rough
            if name == "steel":
                _brushed_normal(m, shader)
            self.materials[name] = m
        return self.materials[name]

    def _make(self, name, center, verts, faces, mat, axis="Z", bevel=0., smooth=False):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(verts, [], faces)
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        self._register(obj, name)
        bpy.context.collection.objects.link(obj)
        obj.location = center
        obj.rotation_euler = _orient(axis).to_euler()
        mesh.materials.append(self.material(mat))
        if mat == "steel":
            uv = mesh.uv_layers.new()
            for face in mesh.polygons:
                a, b = ((1, 2), (0, 2), (0, 1))[max(range(3), key=lambda k: abs(face.normal[k]))]
                for i in face.loop_indices:
                    p = mesh.vertices[mesh.loops[i].vertex_index].co
                    uv.data[i].uv = (p[a], p[b])
        if smooth:
            mesh.shade_smooth()
            mesh.set_sharp_from_angle(angle=math.radians(42))
        if bevel > 0:
            mod = obj.modifiers.new("Edge relief", "BEVEL")
            mod.width, mod.segments, mod.harden_normals = bevel, 2, True
            mod.limit_method = "ANGLE"
            mod.angle_limit = .65
            obj.modifiers.new("Panel normals", "WEIGHTED_NORMAL").keep_sharp = True
        return obj

    def group(self, name, pivot, objects):
        parent = bpy.data.objects.new(name, None)
        self._register(parent, name)
        parent.location = pivot
        bpy.context.collection.objects.link(parent)
        # Objects are authored in world coordinates. Preserve child animation axes.
        for obj in objects:
            if isinstance(obj, str):
                obj = self.created[obj]
            if obj.parent:
                raise ValueError(f"{obj.name} already belongs to {obj.parent.name}")
            obj.parent = parent
            obj.location -= Vector(pivot)
        return parent

    def box(self, name, center, size, mat="blue", bevel=.012):
        _positive(*size)
        a, b, c = (s/2 for s in size)
        verts = [(x, y, z) for z in (-c,c) for x,y in ((-a,-b),(a,-b),(a,b),(-a,b))]
        faces = [(3,2,1,0),(4,5,6,7)]+[(i,(i+1)%4,4+(i+1)%4,i+4) for i in range(4)]
        return self._make(name, center, verts, faces, mat, bevel=min(bevel,.34*min(size)))

    def beam(self, name, a, b, width, depth, mat="steel"):
        v = Vector(b)-Vector(a)
        obj = self.box(name, (Vector(a)+Vector(b))/2, (width,depth,v.length), mat)
        obj.rotation_euler = _orient(v).to_euler()
        return obj

    def lathe(self, name, center, profile, axis="Z", mat="steel", sides=48):
        profile = [(z, 0 if abs(r) < 1e-8 else r) for z,r in profile]
        if profile and profile[0] == profile[-1]:
            profile.pop()
        if (not 3 <= sides <= 256 or not 3 <= len(profile) <= 512
                or any(r < 0 or not math.isfinite(z+r) for z,r in profile)):
            raise ValueError(name+": invalid lathe profile")
        # Orient the profile so the exterior normals point outwards.
        if sum((z2-z)*(r+r2) for (z,r),(z2,r2) in zip(profile, profile[1:]+profile[:1])) < 0:
            profile.reverse()
        verts, faces, rings = [], [], []
        for z,r in profile:
            row = []
            for i in range(sides if r else 1):
                t = 2*math.pi*i/sides
                row.append(len(verts))
                verts.append((r*math.cos(t),r*math.sin(t),z))
            rings.append(row)
        for row, nxt in zip(rings, rings[1:]+rings[:1]):
            for i in range(sides):
                face = tuple(dict.fromkeys([row[i%len(row)],row[(i+1)%len(row)],
                                            nxt[(i+1)%len(nxt)],nxt[i%len(nxt)]]))
                if len(face) >= 3:
                    faces.append(face)
        return self._make(name, center, verts, faces, mat, axis, smooth=sides>=12)

    def rod(self, name, a, b, radius, mat="steel", sides=32):
        delta = Vector(b)-Vector(a)
        h = delta.length/2
        _positive(radius,h)
        return self.lathe(name, (Vector(a)+Vector(b))/2, [(-h,0),(-h,radius),(h,radius),(h,0)], delta, mat, sides)

    def ring(self, name, center, outer, inner, length, axis="Z", mat="steel"):
        _positive(inner,outer-inner,length)
        h = length/2
        return self.lathe(name, center, [(-h,inner),(-h,outer),(h,outer),(h,inner)], axis, mat)

    def loft(self, name, center, sections, mat="blue"):
        verts, faces = [], []
        for z,w,d,r in sections:
            _positive(w,d)
            if verts and z <= verts[-1][2]:
                raise ValueError(name+": ascending loft sections required")
            r = max(.00001,min(r,.499*w,.499*d))
            for i,(a,b) in enumerate(((1,1),(-1,1),(-1,-1),(1,-1))):
                for j in range(5):
                    t = (i+j/4)*math.pi/2
                    verts.append((a*(w/2-r)+r*math.cos(t), b*(d/2-r)+r*math.sin(t), z))
        if len(verts)<40:
            raise ValueError(name+": at least two sections")
        for k in range(0,len(verts)-20,20):
            for i in range(20):
                a,b = k+i,k+(i+1)%20
                faces.append((a,b,b+20,a+20))
        faces.extend((list(reversed(range(20))),list(range(len(verts)-20,len(verts)))))
        return self._make(name,center,verts,faces,mat,smooth=True)

    def tube(self, name, points, radius, mat="steel", bend=.08):
        _positive(radius)
        pts = [Vector(p) for p in points]
        if len(pts)<2 or any((a-b).length<1e-6 for a,b in zip(pts,pts[1:])):
            raise ValueError(name+": need distinct adjacent pipe points")
        path = [pts[0]]
        for a,b,c in zip(pts,pts[1:],pts[2:]):
            u,v = (a-b).normalized(),(c-b).normalized()
            angle = u.angle(v)
            if angle<.001:
                raise ValueError(name+": no immediate U turn")
            if angle>math.pi-.001 or bend<=0:
                path.append(b)
                continue
            span = min(.48*(a-b).length,.48*(c-b).length,bend/math.tan(angle/2))
            center = b+(u+v).normalized()*span/math.cos(angle/2)
            left, right = b+u*span-center, b+v*span-center
            # mathutils slerp returns a direction. Keep the actual fillet
            # radius, including bends shortened to fit tight pipe runs.
            radius_at_corner = left.length
            u, v = left.normalized(), right.normalized()
            path.extend(center+radius_at_corner*u.slerp(v,i/6) for i in range(7))
        path.append(pts[-1])
        # Parallel-transport the section so elbows stay round on all axes.
        vertices, faces = [], []
        normal = (path[1]-path[0]).orthogonal().normalized()
        for j,p in enumerate(path):
            tangent = (path[min(j+1,len(path)-1)]-path[max(0,j-1)]).normalized()
            side = tangent.cross(normal).normalized()
            normal = side.cross(tangent).normalized()
            for i in range(16):
                t = math.pi*i/8
                vertices.append(p+radius*(math.cos(t)*normal+math.sin(t)*side))
                if j:
                    a,b = (j-1)*16+i, (j-1)*16+(i+1)%16
                    faces.append((a,b,b+16,a+16))
        faces.extend((list(reversed(range(16))),list(range(len(vertices)-16,len(vertices)))))
        return self._make(name, path[0], [v-path[0] for v in vertices], faces, mat, smooth=True)

    def bolts(self, name, center, radius, count, axis="Z", size=.016, mat="chrome"):
        _positive(radius,size)
        if not 3 <= count <= 128:
            raise ValueError(name+": use 3 to 128 bolts")
        # One mesh per bolt circle, with six flat faces and a chamfered rim.
        verts, faces = [], []
        for n in range(count):
            angle = 2*math.pi*n/count
            offset = len(verts)
            for z,r in ((0,1),(.68,1),(.8,.82)):
                for i in range(6):
                    t = math.pi*i/3
                    verts.append((radius*math.cos(angle)+r*size*math.cos(t),
                                  radius*math.sin(angle)+r*size*math.sin(t),z*size))
            for k in (offset,offset+6):
                for i in range(6):
                    a,b = k+i,k+(i+1)%6
                    faces.append((a,b,b+6,a+6))
            faces.extend((list(reversed(range(offset,offset+6))),list(range(offset+12,offset+18))))
        return self._make(name,center,verts,faces,mat,axis)

    def flange(self, name, center, radius, axis="Z", mat="steel", bolts=8):
        r, n, c = radius, _axis(axis), Vector(center)
        parts = [self.ring(name+"_collar", c, r, r*.47, .26*r, n, mat),
                 self.ring(name+"_seal", c+n*.14*r, r*.64, r*.47, .03*r, n, "rubber")]
        if bolts:
            parts.append(self.bolts(name+"_studs", c+n*.13*r, .8*r, bolts, n, .096*r))
        return self.group(name,c,parts)

    def bearing(self, name, center, radius, axis="X"):
        r = radius
        return self.group(name,center,[
            self.ring(name+"_outer",center,r,.81*r,.48*r,axis,"steel"),
            self.ring(name+"_shield",center,.81*r,.56*r,.41*r,axis,"rubber"),
            self.ring(name+"_inner",center,.56*r,.43*r,.49*r,axis,"chrome")])

    def frame(self, name, center, size, width=.06, mat="navy"):
        _positive(width,min(size)-2*width)
        parts = []
        for i in range(3):
            j,k = (i+1)%3,(i+2)%3
            dims = [width]*3
            dims[i] = size[i] if i==2 else size[i]-2*width
            for a in (-.5,.5):
                for b in (-.5,.5):
                    p = Vector(center)
                    p[j] += a*(size[j]-width)
                    p[k] += b*(size[k]-width)
                    parts.append(self.box(name+"_"+str(len(parts)),p,dims,mat,width*.11))
        return self.group(name,center,parts)

    def vent(self, name, center, width, height, rows=8, mat="dark"):
        if not 1 <= rows <= 96:
            raise ValueError(name+": invalid louver count")
        pitch = height/rows
        parts = [self.box(name+"_recess",center,(width,pitch*.12,height),"rubber",.003)]
        for j in range(rows):
            p = Vector(center)+Vector((0,-pitch*.31,(j+.5)*pitch-height*.5))
            blade = self.box(name+"_"+str(j),p,(width*.97,pitch*.5,pitch*.29),mat,.005)
            blade.rotation_euler.x = math.radians(-28)
            parts.append(blade)
        return self.group(name,center,parts)

    def port(self, name, face, direction, dn):
        if type(dn)!=int or not 1 <= dn <= 10000:
            raise ValueError(name+": invalid DN")
        obj = self.group(name,face,[])
        obj.rotation_euler = _orient(direction).to_euler()
        obj["tn_dn"] = dn
        return obj


kit = IndustrialParts()
