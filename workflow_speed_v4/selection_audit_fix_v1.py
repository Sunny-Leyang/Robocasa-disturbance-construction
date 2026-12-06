"""Correct only duplicate audit kwargs; preserve the complete original selector."""
import ast
import copy
import inspect

def transform(source):
    tree=ast.parse(source); original=copy.deepcopy(tree);found=[]
    for node in ast.walk(tree):
        if (isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id=='dict'
            and any(k.arg is None and isinstance(k.value,ast.Name)and k.value.id=='reason'for k in node.keywords)
            and {'at_unix','family','task','episode','event'}.issubset({k.arg for k in node.keywords})):
            found.append(node)
    if len(found)!=1:raise ValueError('EXACT_ORIGINAL_SELECTION_AUDIT_CALL_REQUIRED')
    node=found[0]
    if node.args:raise ValueError('ORIGINAL_AUDIT_MAPPING_CHANGED')
    node.args=[ast.Name(id='reason',ctx=ast.Load())]
    node.keywords=[k for k in node.keywords if k.arg is not None]
    ast.fix_missing_locations(tree)
    return original,tree

def attach(resident):
    _,tree=transform(inspect.getsource(resident.select_gpu))
    exec(compile(tree,resident.select_gpu.__code__.co_filename+':audit-merge-v1','exec'),resident.select_gpu.__globals__)
    return resident
