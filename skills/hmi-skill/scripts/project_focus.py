"""Bounded, read-only context for engineering work. No generated edit authorizations."""
from collections import Counter, defaultdict, deque
from pathlib import PurePosixPath

from project_references import _key
from project_integrity import _device
from project_bindings import _offset
import project_index


def _identity(item):
    kind = item["kind"]
    owner = _key(item.get("pageId")) if kind=="widget" else ""
    if kind=="point":
        owner = _device(item.get("deviceId"))
    return kind, owner, _key(item.get("id"))


def _ref(node):
    return {k:node[k] for k in ("kind","id","pageId","deviceId") if k in node}


def _address(item):
    owner = _device(item.get("deviceId"))
    segment, address = _key(item.get("segment")), _key(item.get("address"))
    offset = _offset(segment,address) if owner=="0" else None
    if offset:
        segment, address = offset[0].casefold(),offset[1]
    return owner, segment, address


def _pair(ref, page):
    if ref["kind"]=="page" and not ref.get("id"):
        return dict(ref,id=page)
    if ref["kind"]=="widget" and not ref.get("pageId"):
        return dict(ref,pageId=page)
    return ref


class Graph:
    def __init__(self, files):
        self.nodes = []
        self.lookup = defaultdict(list)
        self.neighbors = defaultdict(list)
        self.edges = []
        self.reviews = []
        self.members = defaultdict(list)
        pages = {}
        project = next((n["id"] for f in files.values() for n in f["nodes"] if n["kind"]=="project"),None)
        skipped = set()
        for path, facts in files.items():
            if facts["kind"]=="template" and not any(project and n.get("projectId")==project for n in facts["nodes"]):
                skipped.add(path)
                self.reviews.append(dict(code="unmatchedTemplate",count=1,path=path))
                continue
            for item in facts["nodes"]:
                node = dict(item, path=path)
                self.nodes.append(node)
                self.lookup[_identity(node)].append(node)
                if node["kind"]=="page":
                    pages[PurePosixPath(path).with_suffix(".lua").as_posix()] = node["id"]
                elif node["kind"]=="point":
                    loc = _address(node)
                    if all(loc):
                        self.lookup[("address",*loc)].append(node)
                    if loc[0]:
                        self.lookup[("point","",_key(node["id"]))].append(node)
                    self.members[("device","",loc[0])].append(node)
                elif node["kind"]=="widget":
                    self.members[("page","",_key(node["pageId"]))].append(node)
        for path, facts in files.items():
            if path in skipped:
                continue
            self.reviews.extend(dict(r,path=path) for r in facts["reviews"])
            page = pages.get(path,"")
            if facts["kind"]=="lua" and not page and facts["links"]:
                self.reviews.append(dict(code="luaUnpairedScript",count=1,path=path))
            for item in facts["links"]:
                edge = dict(item,path=path)
                keys = set()
                for role in ("source","target"):
                    ref = _pair(item[role],page)
                    address = ref["kind"]=="address"
                    key = ("address",*_address(ref)) if address else _identity(ref)
                    known = self.lookup.get(key,())
                    edge[role] = ref
                    if len(known)==1:
                        if address:
                            edge["viaAddress"] = ref
                        edge[role] = _ref(known[0])
                    elif not (address and not known):
                        edge["review"] = True
                        edge["resolution"] = "ambiguous" if known else "unresolved"
                    keys.update(_identity(node) for node in known)
                    if not known and not address:
                        keys.add(key)
                if edge.get("review"):
                    code = edge.get("resolution","candidate")+"Reference"
                    row = dict(code=code,path=path,count=1,pathComponents=edge.get("pathComponents",[]))
                    if "line" in edge:
                        row["lines"] = [edge["line"]]
                    self.reviews.append(row)
                for key in keys:
                    self.neighbors[key].append(len(self.edges))
                self.edges.append(edge)

    def nearby(self, targets, depth):
        # Descend into members only for explicitly selected parents. A single
        # signal must not drag in every sibling of its device or display page.
        seen, emitted = set(), set()
        todo = deque()
        for target in targets:
            key = _identity(target)
            todo.append((key,1))
            todo.extend((_identity(n),1) for n in self.members.get(key,()))
        results = []
        while todo:
            key, distance = todo.popleft()
            if key in seen:
                continue
            seen.add(key)
            for index in self.neighbors.get(key,()):
                if index in emitted:
                    continue
                emitted.add(index)
                edge = self.edges[index]
                results.append(dict(edge,depth=distance))
                if distance<depth and not edge.get("review"):
                    for role in ("source","target"):
                        ref = edge[role]
                        if ref["kind"]!="address":
                            todo.append((_identity(ref),distance+1))
        return results


def _select(graph, args):
    if args.request is not None:
        from project_intent import analyze
        if not args.request.strip() or len(args.request)>2048:
            raise ValueError("Use a nonempty request of at most 2048 characters")
        return analyze(args.request,graph.nodes,limit=8)
    if args.widget is not None and args.page is None:
        raise ValueError("Specify --page with --widget")
    if args.point is not None:
        key = ("point",_device(args.device),_key(args.point))
    elif args.device is not None:
        key = ("device","",_key(args.device))
    elif args.widget is not None:
        key = ("widget",_key(args.page),_key(args.widget))
    elif args.page is not None:
        key = ("page","",_key(args.page))
    else:
        return dict(intent="overview",status="overview",matches=[],steps=[],questions=[])
    found = graph.lookup.get(key,[])
    status = "matched" if len(found)==1 else "ambiguous" if found else "unresolved"
    return dict(intent="query",status=status,matches=found[:8],candidateCount=len(found),steps=[],
                questions=[] if status=="matched" else ["请核对设备、页面和目标 ID。"])


def relink_operations(catalog, pairs):
    """Only generate exact owner-qualified selectors when every ID resolves uniquely."""
    from collections import defaultdict
    points = defaultdict(list)
    for row in catalog.rows:
        target = row["target"]
        if target["kind"] == "point":
            points[target["id"]].append(target)
    if all(len(points[key]) == 1 for pair in pairs for key in pair):
        return [dict(id="relink"+str(i), op="points.relink", target=points[old][0], replacement=points[new][0])
                for i,(old,new) in enumerate(pairs,1)]


def _preflight(project, revision, plan):
    from types import SimpleNamespace
    from project_changes import Snapshot, _mapping, _proposal
    snap = Snapshot(project)
    if snap.revision!=revision:
        raise ValueError("Project changed during planning. Refresh the saved project.")
    try:
        report, _ = _proposal(snap, _mapping(plan["suggestedMapping"]), SimpleNamespace(offset=0,limit=6))
    except ValueError as exc:
        # Do not copy data from a script, path or device connection into a plan.
        reason = str(exc)
        if not reason.isascii() or not reason.replace("_","").isalnum() or len(reason)>64:
            reason = "offline_validation_failed"
        report = dict(success=False,code=reason)
    snap.verify(snap.hashes)
    plan["projectWidePreview"] = report
    if not report["success"]:
        plan.pop("suggestedMapping")
        plan["questions"].append("请核对预检中列出的冲突或未确定引用，暂不生成写入计划。")
    else:
        from object_catalog import Catalog
        operations = relink_operations(Catalog(snap),sorted(plan["suggestedMapping"].items()))
        if operations:
            plan["suggestedOperations"] = dict(revision=revision, operations=operations)
            plan["steps"].append("确认全工程改绑范围后，将 suggestedOperations 交给 workflow prepare --operations-file，核对写入影响。")
        else:
            plan["steps"].append("预检按全工程计算。先核对原点和目标点的设备归属。")


def query(args):
    if not 1<=args.limit<=100 or args.offset<0:
        raise ValueError("Require offset >= 0 and limit between 1 and 100")
    if args.point is not None and (args.page is not None or args.widget is not None):
        raise ValueError("Use --point with optional --device, or --page with optional --widget")
    if (args.request is not None or args.review_code is not None or args.list_kind is not None) and (args.widget is not None or args.point is not None):
        raise ValueError("Use --request or exact selectors separately")
    if any(x is not None and not _key(x) for x in (args.page,args.widget,args.point,args.device)):
        raise ValueError("Target IDs must not be empty")
    revision, files, stats = project_index.read(args)
    graph = Graph(files)
    selection = _select(graph,args)
    targets = selection.pop("matches")
    status = selection["status"]
    # Candidates are suggestions, never treat an ambiguous selection as an edit scope.
    if status=="matched" and any(len(graph.lookup[_identity(t)])!=1 for t in targets):
        status = selection["status"] = "ambiguous"
        selection.pop("suggestedMapping",None)
        selection["questions"] = ["存在重复标识，请先运行 audit 核对目标。"]
    if status!="matched":
        selection.pop("suggestedMapping",None)
    if selection.get("suggestedMapping"):
        _preflight(args.project, revision, selection)
    rows = graph.nearby(targets,args.depth) if status=="matched" else []
    if args.list_kind:
        rows = [n for n in graph.nodes if n["kind"]==args.list_kind]
    reviews = Counter()
    for row in graph.reviews:
        reviews[row["code"]] += row["count"]
    if args.review_code:
        groups = {}
        for row in graph.reviews:
            if row["code"]!=args.review_code:
                continue
            sample = groups.setdefault(row["path"],dict(path=row["path"],code=row["code"],count=0,examples=[]))
            sample["count"] += row["count"]
            if len(sample["examples"])<3:
                sample["examples"].append({k:row[k] for k in ("lines","pathComponents") if k in row})
        rows = list(groups.values())
    paths = {r["path"] for r in rows}
    end = args.offset+args.limit
    visible = rows[args.offset:end]
    names = sorted({row["path"] for row in targets + visible})
    return dict(success=True,level="saved-source",revision=revision,readOnly=True,
                nativeValidationExecuted=False,index=stats,
                summary=dict(entities=dict(Counter(x["kind"] for x in graph.nodes)),
                             references=len(graph.edges),reviewCounts=dict(reviews)),
                plan=selection,targets=targets,total=len(rows),filesMatched=len(paths),
                byRelation=dict(Counter(r.get("relation",r.get("kind","review")) for r in rows)),
                sourceHashes={path:files[path]["sha256"] for path in names},
                matches=visible,nextOffset=end if end<len(rows) else None)
