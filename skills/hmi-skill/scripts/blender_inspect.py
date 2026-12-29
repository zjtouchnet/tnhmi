"""Blender background worker: reimport a self-contained GLB; no .blend or user code."""
import json
import sys
from pathlib import Path

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def inspect(target):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(target/"model.glb"))
    scene = bpy.context.scene
    objects = [obj for obj in scene.objects if obj.type == 'MESH']
    vertices, polygons, owners, bounds = [], [], [], {}
    for obj in objects:
        offset = len(vertices)
        vertices.extend(obj.matrix_world @ v.co for v in obj.data.vertices)
        for face in obj.data.polygons:
            polygons.append([i+offset for i in face.vertices])
            owners.append(obj.name)
        xyz = list(zip(*vertices[offset:]))
        bounds[obj.name] = ([min(a) for a in xyz],[max(a) for a in xyz])
    tree = BVHTree.FromPolygons(vertices, polygons)
    xyz = list(zip(*vertices))
    low, high = Vector([min(a) for a in xyz]), Vector([max(a) for a in xyz])
    middle, span = (low+high)*.5, (high-low).length
    # Connected components of expanded bounds are a conservative support test.
    # Contact with other bounds does not prove a real mechanical connection.
    epsilon = max(.001,span*.0005)
    ground = {name for name,(a,b) in bounds.items() if a[2] <= low.z+epsilon}
    todo = set(bounds)-ground

    def flood(seed):
        queue = list(seed)
        while queue and todo:
            a,b = bounds[queue.pop()]
            joined = {name for name in todo if all(bounds[name][0][i] <= b[i]+epsilon and
                      a[i] <= bounds[name][1][i]+epsilon for i in range(3))}
            todo.difference_update(joined)
            seed.update(joined)
            queue.extend(joined)
        return seed

    def gap(part, support):
        a,b = bounds[part]
        c,d = bounds[support]
        # Signed separation in Blender XYZ, from the loose group to the base.
        delta = [max(c[i]-b[i],0)-max(a[i]-d[i],0) for i in range(3)]
        return sum(v*v for v in delta),part,support,delta

    flood(ground)
    detached = sorted(todo)
    gaps = []
    while todo and len(gaps) < 16:
        first = min(todo)
        todo.remove(first)
        cluster = flood({first})
        _,part,support,delta = min(gap(p,s) for p in cluster for s in ground)
        gaps.append(dict(count=len(cluster),part=part,near=support,
                         gapMm=[round(x*1000,2) for x in delta]))
    visible, views = set(), {}
    for view, axis in (("front",(0,-1,0)), ("side",(1,0,0)), ("top",(0,0,1)), ("iso",(.64,-1,.58))):
        normal = Vector(axis).normalized()
        right = Vector((1,0,0)) if view=="top" else Vector((-normal.y,normal.x,0)).normalized()
        up = normal.cross(right)
        mask = []
        width = max(v.dot(right) for v in vertices)-min(v.dot(right) for v in vertices)
        height = max(v.dot(up) for v in vertices)-min(v.dot(up) for v in vertices)
        x0 = min(v.dot(right) for v in vertices)
        z0 = max(v.dot(up) for v in vertices)
        camera = middle.dot(normal)+span
        for y in range(96):
            row = 0
            origin = normal*camera + up*(z0-height*(y+.5)/96)
            for x in range(96):
                index = tree.ray_cast(origin+right*(x0+width*(x+.5)/96),-normal)[2]
                if index is not None:
                    visible.add(owners[index])
                    row |= 1<<x
            mask.append(row)
        views[view] = dict(mask=mask,aspect=width/max(1e-6,height),
                           fill=round(sum(r.bit_count() for r in mask)/9216,4))
    # A rotary group is visible if any of its mesh descendants was hit.
    groups = set()
    for obj in objects:
        parent = obj.parent
        while parent:
            groups.add(parent.name)
            if obj.name in visible:
                visible.add(parent.name)
            parent = parent.parent
    report = dict(size=list(high-low), floor=low.z, detached=detached, gaps=gaps,
                  unseen=sorted((set(bounds) | groups)-visible), views=views)
    (target/"geometry.json").write_text(json.dumps(report),encoding="utf8")
    # Shaded and neutral clay views use the same orthographic framing.
    scene.render.engine = 'BLENDER_WORKBENCH'
    scene.display.shading.light = 'STUDIO'
    scene.display.shading.show_cavity = True
    scene.display.shading.cavity_type = 'WORLD'
    scene.display.shading.show_shadows = True
    scene.render.resolution_x = scene.render.resolution_y = 512
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    bpy.ops.object.camera_add()
    scene.camera = cam = bpy.context.object
    cam.data.type = 'ORTHO'
    cam.data.clip_end = max(100,span*6)
    for view,axis in (("iso",(.64,-1,.58)),("front",(0,-1,0)),("side",(1,0,0)),("top",(0,0,1))):
        normal = Vector(axis).normalized()
        cam.location = middle + normal*span*2
        rotation = (-normal).to_track_quat('-Z','Y')
        cam.rotation_euler = rotation.to_euler()
        local = [rotation.inverted()@(v-middle) for v in vertices]
        cam.data.ortho_scale = 2.12*max(max(abs(p.x),abs(p.y)) for p in local)
        scene.display.shading.color_type = 'MATERIAL' if view=="iso" else 'SINGLE'
        scene.render.filepath = str(target/(view+".png"))
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    inspect(Path(sys.argv[-1]))
