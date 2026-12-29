"""System gallery equipment for a new mixed 3D / control project."""
import math
from types import SimpleNamespace

from page_compose import identifier, require
import scene_compose
import scene_create
import scene_native


class Gallery:
    """Per-build cache. Never trust a model path supplied by the spec."""
    def __init__(self, root, owned):
        self.root, self.owned = root, owned
        self.designer = scene_native.executable(None)
        rows = scene_native.invoke(self.designer, mode="gallery")["items"]
        self.codes, self.names = scene_create.index_catalog(rows)[:2]
        self.rows = rows
        self.models = {}

    def code(self, title):
        require(isinstance(title, str) and title.isprintable() and 0 < len(title.strip()) <= 100,
                "Use a gallery code or exact model title")
        name = title.strip().casefold()
        if name in self.codes:
            return self.codes[name]
        key = scene_create.key(name)
        matches = self.names.get(key, ())
        if key and len(matches) == 1:
            return next(iter(matches))
        suggestions = []
        for code, zh, en, tags in self.rows:
            if name in (zh+" "+en+" "+tags).casefold():
                suggestions.append(code+" "+zh)
                if len(suggestions) == 4:
                    break
        raise ValueError("Check 3D gallery subject " + title + ". Choose exact code: " + ", ".join(suggestions))

    def model(self, code):
        if code not in self.models:
            with scene_compose.staging(self.root.parent, ".hmi-model-") as temp:
                source, review = scene_create.make_model(SimpleNamespace(designer=self.designer),
                    temp/"asset", ("gallery", code, None, None, None, None, None), {})
                require(not review, "Review model " + code)
                metrics = {}
                data, definition = scene_compose.template(temp, source, metrics, self.designer)
            ref = "assets/3d/" + scene_native.model_digest(data) + ".glb"
            if ref not in self.owned:
                path = self.root/ref
                if not self.owned:
                    path.parent.mkdir(parents=True)
                with path.open("xb") as stream:
                    self.owned.add(ref)
                    stream.write(data)
            self.models[code] = ref, definition, metrics["triangles"], len(data)
        return self.models[code]

    def scene(self, design, resolve):
        entries = design.pop("scene")
        require(isinstance(entries, list) and 1 <= len(entries) <= 32, "Supply 1..32 gallery instances")
        metrics = {key:ref for key, _, ref in design.get("metrics", [])}
        objects, ids = [], set()
        for row in entries:
            require(isinstance(row, list) and len(row) in (3,4),
                    "Use [objectId, gallery title or code, caption, optional [BOOL metric, off, on]]")
            name, title, label = row[:3]
            require(identifier(name).casefold() not in ids, "Duplicate 3D instance ID")
            ids.add(name.casefold())
            require(isinstance(label, str) and label.isprintable() and label.strip(), "Use a short model label")
            instance = dict(id=name, label=label, labelVisible=True, width=3.4, depth=3.1)
            if len(row) == 4:
                feedback = row[3]
                require(isinstance(feedback, list) and len(feedback)==3 and
                        all(isinstance(v,str) and v.isprintable() and v.strip() for v in feedback)
                        and feedback[0] in metrics and feedback[1] != feedback[2],
                        "Use [metric ID, off caption, on caption] for 3D feedback")
                binding = resolve(metrics[feedback[0]], feedback=True)
                require(binding["type"] == "BOOL", "Scene feedback must use a BOOL metric")
                instance.update(statusSource=dict(sourceType="deviceVariable", deviceVariable=binding),
                                states=[dict(value="0", text=feedback[1], color="#93A4B5"),
                                        dict(value="1", text=feedback[2], color="#19CCFF")])
            objects.append((instance, self.code(title)))
        # Diagram-scale cells only. A surveyed layout belongs in scene-create.
        cols = min(len(objects), math.ceil(math.sqrt(1.5*len(objects))))
        models, assets, triangles = {}, {}, 0
        for i,(item,code) in enumerate(objects):
            ref, definition, count, size = self.model(code)
            assets[ref] = size
            triangles += count
            require(triangles <= 2000000 and sum(assets.values()) <= 120*1048576,
                    "3D page budget exceeded. Split the equipment into more pages")
            item.update(position=[4.5*(i%cols), 0, 4.2*(i//cols)], model=ref)
            if definition:
                models[item["id"]] = definition
        result = dict(version=1, instances=[item for item,_ in objects], cutaway=False,
                      camera=dict(yaw=-16, pitch=23, zoom=1.37 if len(objects)==2 else 1,
                                  minZoom=.25, maxZoom=12))
        if models:
            result["automation"] = dict(models=models)
        return result
