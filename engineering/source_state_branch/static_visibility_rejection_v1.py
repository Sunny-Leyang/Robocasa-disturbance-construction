"""Classify a measured failed gate, never grant Static or physics approval."""
import math

def measured_d4_visibility_rejection(v):
 if not(v.get('family')=='D4'and v.get('task')=='ReturnWashingSupplies'and v.get('status')=='FAILED_STATIC_GATE'and v.get('static_safety_pass')is False and v.get('visibility_screen_pass')is False and v.get('simulation_integrated')is False and v.get('native_state_unchanged')is True):return False
 if v.get('action_target_updates')!=0 or v.get('integrated_substeps')!=0:return False
 if 'original static >=64px and >=16px edge gate'not in v.get('visibility_scope',''):return False
 passes=[]
 for key in ['visibility_before','visibility_after']:
  r=v.get(key,{})
  pixels=r.get('visible_pixels');edge=r.get('edge_margin_px')
  if type(pixels)is not int or pixels<0 or type(edge)not in(int,float)or not math.isfinite(edge)or edge<0:return False
  passes.append(pixels>=64 and edge>=16)
 return not all(passes)
