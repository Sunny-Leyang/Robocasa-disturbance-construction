"""Workflow-only, bounded reuse of the original CPU discovery implementation.

No Source, role, physics, discovery version, cursor, reject, or freezer code is
changed. Tasks without an existing Source adapter remain explicit gaps.
"""
import ast
import copy
import inspect


def allow_approved_source(family, task, owners, approved, counts):
    """Prepare approved Source evidence only for a Task without a first formal Full."""
    try:
        owner = owners[task]
        if isinstance(owner, dict):
            identity = (owner['family'], str(owner['split']).upper())
        else:
            identity = (owner[0], str(owner[1]).upper())
        count = counts.get((family, task))
        return (identity == (family, 'TRAIN') and task in approved.get(family, {})
                and type(count) is int and count == 0)
    except (KeyError, TypeError, IndexError):
        return False


def transform_source(source):
    tree = ast.parse(source)
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.If) or len(node.body) != 1 or not isinstance(node.body[0], ast.Continue):
            continue
        expected = "task in read(SERVICE / 'quota.json')['approved_tasks'].get(family, {})"
        if ast.unparse(node.test) == expected:
            found.append(node)
    if len(found) != 1:
        raise ValueError('EXACT_ORIGINAL_APPROVED_TASK_SKIP_REQUIRED')
    original = copy.deepcopy(tree)
    selected = found[0]
    selected.test = ast.BoolOp(op=ast.And(), values=[selected.test,
        ast.UnaryOp(op=ast.Not(), operand=ast.Call(func=ast.Name(id='_approved_cpu_source_allowed', ctx=ast.Load()),
            args=[ast.Name(id='family', ctx=ast.Load()), ast.Name(id='task', ctx=ast.Load())], keywords=[]))])
    ast.fix_missing_locations(tree)
    # Return both trees so the freeze/test can prove the single control delta.
    return original, tree


def attach(resident,successor_binding=None):
    source = inspect.getsource(resident.cpu_step)
    _, tree = transform_source(source)
    if successor_binding is not None:
        from orchestrator import pinned
        successor = pinned(successor_binding)
        nodes = [node for node in ast.walk(tree) if isinstance(node, ast.BinOp)
                 and ast.unparse(node) == "HERE / 'fill_saved_alcohol_v3.py'"]
        if len(nodes) != 1:
            raise ValueError('EXACT_ORIGINAL_SAVED_SUPPLIER_REQUIRED')
        class Replace(ast.NodeTransformer):
            def visit_BinOp(self,node):
                if node is nodes[0]: return ast.Name(id='_stageb_missing_task_supplier',ctx=ast.Load())
                return self.generic_visit(node)
        tree = Replace().visit(tree)
        ast.fix_missing_locations(tree)
        resident.cpu_step.__globals__['_stageb_missing_task_supplier'] = successor
        # Preserve the original no-simulator child wrapper for the successor.
        cli_tree=ast.parse(inspect.getsource(resident.cli))
        sets=[node for node in ast.walk(cli_tree) if isinstance(node,ast.Set)
              and any(isinstance(child,ast.Constant) and child.value=='fill_saved_alcohol_v3.py'
                      for child in ast.walk(node))]
        if len(sets)!=1: raise ValueError('EXACT_ORIGINAL_PURE_CPU_ALLOWLIST_REQUIRED')
        sets[0].elts.append(ast.Call(func=ast.Name(id='str',ctx=ast.Load()),
                                    args=[ast.Name(id='_stageb_missing_task_supplier',ctx=ast.Load())],keywords=[]))
        ast.fix_missing_locations(cli_tree)
        resident.cli.__globals__['_stageb_missing_task_supplier']=successor
        exec(compile(cli_tree,resident.cli.__code__.co_filename+':source-successor-no-simulator','exec'),
             resident.cli.__globals__)

    def allowed(family, task):
        quota = resident.read(resident.SERVICE/'quota.json')
        owners = resident.q9_guard.owners()
        context = resident.controlled_context.build_context(
            resident.read(resident.SERVICE/'production_index.json'), owners)
        return allow_approved_source(family, task, owners, quota['approved_tasks'], context['formal_counts'])
    resident.cpu_step.__globals__['_approved_cpu_source_allowed'] = allowed
    exec(compile(tree, resident.cpu_step.__code__.co_filename + ':controlled-cpu-refill-v1', 'exec'),
         resident.cpu_step.__globals__)
    return resident
