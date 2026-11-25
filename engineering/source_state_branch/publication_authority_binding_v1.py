"""Bind a source-authority successor at module scope, preserving original release verification."""
import ast

def bind_source_authority(source,binding):
 anchor='original.verify_backend_release(control)'
 if source.count(anchor)!=1:raise ValueError('EXACT_PUBLICATION_RELEASE_ANCHOR_REQUIRED')
 matches=[]
 for n in ast.parse(source).body:
  if isinstance(n,ast.Expr)and isinstance(n.value,ast.Call):
   f=n.value.func
   if isinstance(f,ast.Attribute)and isinstance(f.value,ast.Name)and f.value.id=='original'and f.attr=='verify_backend_release':matches.append(n)
 if len(matches)!=1:raise ValueError('PUBLICATION_RELEASE_ANCHOR_MUST_BE_MODULE_SCOPED')
 if set(binding)!={'path','sha256'}or len(binding['sha256'])!=64:raise ValueError('FROZEN_SOURCE_AUTHORITY_BINDING_REQUIRED')
 result=source.replace(anchor,anchor+';control=dict(control,authority='+repr(binding)+')');ast.parse(result);return result
