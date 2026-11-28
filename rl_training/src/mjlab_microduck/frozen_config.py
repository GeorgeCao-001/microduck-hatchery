"""Read configuration values from a frozen run; templates supply Python types."""

from copy import copy, deepcopy
import dataclasses
import enum
import functools
import importlib
import math
import re
from pathlib import Path


def json_config(value):
    if isinstance(value, enum.Enum):
        return json_config(value.value)
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Non-finite value in effective config")
        return value
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, slice):
        return {"slice": [value.start, value.stop, value.step]}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {field.name: json_config(getattr(value, field.name))
                for field in dataclasses.fields(value)}
    if isinstance(value, dict):
        return {str(key): json_config(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [json_config(item) for item in value]
    if isinstance(value, functools.partial):
        return {"callable": json_config(value.func), "args": json_config(value.args),
                "keywords": json_config(value.keywords)}
    if callable(value) and hasattr(value, "__module__") and hasattr(value, "__qualname__"):
        return {"callable": value.__module__ + "." + value.__qualname__}
    if type(value).__module__.startswith("numpy"):
        return json_config(value.tolist() if hasattr(value, "tolist") else value.item())
    raise TypeError(f"Unsupported effective config value: {type(value).__module__}.{type(value).__qualname__}")


def _callable(reference):
    parts = reference.split(".")
    for split in range(len(parts)-1,0,-1):
        try:
            value = importlib.import_module(".".join(parts[:split]))
        except ModuleNotFoundError as error:
            if error.name != ".".join(parts[:split]):
                # A missing dependency inside an existing module is not a path
                # resolution failure and must not be swallowed.
                if not ".".join(parts[:split]).startswith(error.name+"."):
                    raise
            continue
        for name in parts[split:]:
            value = getattr(value,name)
        if not callable(value):
            raise ValueError(f"Frozen reference is not callable: {reference}")
        return value
    raise ValueError(f"Cannot resolve frozen callable: {reference}")


def restore_frozen(template, data, path="config"):
    """Populate every field from data, preserving compatible dataclass types.

    Never merge current default values into the source run. Unsupported schema
    changes fail before GPU initialization. Matching lambdas reuse only their
    code reference; configuration values still come from the frozen snapshot.
    """
    if data is None:
        return None
    if isinstance(template,enum.Enum):
        return type(template)(data)
    if dataclasses.is_dataclass(template) and not isinstance(template,type):
        fields = dataclasses.fields(template)
        if not isinstance(data,dict) or set(data)!={field.name for field in fields}:
            raise ValueError(f"Frozen dataclass schema is incompatible at {path}")
        result = copy(template)
        for field in fields:
            object.__setattr__(result,field.name,restore_frozen(
                getattr(template,field.name),data[field.name],path+"."+field.name))
        return result
    if isinstance(data,dict) and set(data)=={"slice"}:
        return slice(*data["slice"])
    if isinstance(data,dict) and "callable" in data:
        if set(data)=={"callable","args","keywords"}:
            partial = template if isinstance(template,functools.partial) else None
            return functools.partial(
                restore_frozen(partial.func if partial else None,data["callable"],path+".func"),
                *restore_frozen(partial.args if partial else (),data["args"],path+".args"),
                **restore_frozen(partial.keywords if partial else {},data["keywords"],path+".keywords"),
            )
        if set(data)!={"callable"}:
            raise ValueError(f"Unknown frozen callable encoding at {path}")
        if callable(template) and json_config(template)==data:
            return template
        return _callable(data["callable"])
    if isinstance(data,dict):
        if not isinstance(template,dict):
            template = {}
        result = {}
        for name,value in data.items():
            # JSON object keys are strings. Restore a known non-string key's
            # type from the template (e.g. axis indices in DR ranges), while
            # keeping every value from the original frozen run.
            key = name
            if name not in template:
                matching = [item for item in template
                            if not isinstance(item,str) and str(item)==name]
                if len(matching)==1:
                    key = matching[0]
            sample = template.get(key)
            if sample is None and isinstance(value,dict):
                candidates = [item for item in template.values()
                              if dataclasses.is_dataclass(item) and
                              {f.name for f in dataclasses.fields(item)}==set(value)]
                if candidates:
                    sample = candidates[0]
            result[key] = restore_frozen(sample,value,path+"."+name)
        return result
    if isinstance(data,list):
        samples = template if isinstance(template,(tuple,list)) else ()
        values = [restore_frozen(samples[i] if i<len(samples) else None,value,path+f"[{i}]")
                  for i,value in enumerate(data)]
        return tuple(values) if isinstance(template,tuple) else values
    if isinstance(template,Path):
        return Path(data)
    return deepcopy(data)


def config_differences(before,after,path=""):
    if isinstance(before,dict) and isinstance(after,dict):
        result = []
        for key in sorted(before.keys()|after.keys()):
            location = path+"."+key if path else key
            if key not in before or key not in after:
                result.append({"path":location,"before":before.get(key),"after":after.get(key)})
            else:
                result.extend(config_differences(before[key],after[key],location))
        return result
    return [] if before==after else [{"path":path,"before":before,"after":after}]


def mapping_orders(value,path=""):
    """JSON Pointer paths preserve meaningful dictionary insertion order."""
    orders = {}
    if isinstance(value,dict):
        orders[path] = list(value)
        for key,child in value.items():
            escaped = str(key).replace("~","~0").replace("/","~1")
            orders.update(mapping_orders(child,path+"/"+escaped))
    elif isinstance(value,list):
        for index,child in enumerate(value):
            orders.update(mapping_orders(child,path+"/"+str(index)))
    return orders


def parent_mapping_orders(parent,source_run_dir=None):
    if "config_mapping_orders" in parent:
        return parent["config_mapping_orders"]
    if source_run_dir is None:
        raise ValueError("Legacy sorted JSON requires the original params YAML to preserve observation order")
    import yaml
    orders = {}
    for section in ("env","agent"):
        # BaseLoader reads only scalar/list/mapping data. It does not execute
        # Python tags. Values come from hashed JSON; YAML supplies ordering only.
        path = Path(source_run_dir)/"params"/(section+".yaml")
        tree = yaml.load(path.read_text(),Loader=yaml.BaseLoader)
        orders.update(mapping_orders(tree,"/"+section))
    return orders


def _ordered(data,orders,path=""):
    if isinstance(data,dict):
        names = orders.get(path,list(data))
        if set(names)!=set(data):
            if "callable" not in data:
                raise ValueError(f"Parent order metadata and config keys disagree at {path}")
            names = list(data)  # YAML and JSON encode code references differently.
        return {key:_ordered(data[key],orders,path+"/"+str(key).replace("~","~0").replace("/","~1"))
                for key in names}
    if isinstance(data,list):
        return [_ordered(child,orders,path+"/"+str(index)) for index,child in enumerate(data)]
    return data


def build_resume_config(template,parent,*,iterations,run_name,quiet_tail_s,source_run_dir=None):
    """Use the parent configuration, then change only the declared run controls."""
    from mjlab_microduck.tasks import mdp
    fields = {field.name for field in dataclasses.fields(template)}
    frozen = _ordered({name:parent[name] for name in fields},parent_mapping_orders(parent,source_run_dir))
    cfg = restore_frozen(template,frozen)
    if json_config(cfg)!=frozen:
        raise ValueError("Restored typed configuration differs from the parent snapshot")
    cfg.agent.max_iterations = iterations
    cfg.agent.run_name = run_name
    cfg.agent.resume = True
    if source_run_dir is not None:
        cfg.agent.load_run = "^"+re.escape(Path(source_run_dir).name)+"$"
    if quiet_tail_s is not None:
        push = cfg.env.events["push_robot"]
        if quiet_tail_s:
            push.func = mdp.recovery_teacher_push_with_quiet_tail
            push.params["quiet_tail_s"] = quiet_tail_s
        else:
            from mjlab.envs.mdp import push_by_setting_velocity
            push.func = push_by_setting_velocity
            push.params.pop("quiet_tail_s",None)
    changes = config_differences(frozen,json_config(cfg))
    allowed = {"agent.max_iterations","agent.run_name","agent.resume","agent.load_run",
               "env.events.push_robot.func.callable","env.events.push_robot.params.quiet_tail_s"}
    unexpected = [item["path"] for item in changes if item["path"] not in allowed]
    if unexpected:
        raise ValueError(f"Undeclared resume changes: {unexpected}")
    return cfg,changes
