"""Prototype of the v0.1 material rules + validation against a finished project.

Usage:
    python tools/step_colors.py "<file.step>" step.glb
    blender -b --python tools/rule_prototype.py -- step.glb "<project.blend>"

Prints how many replaced material slots the rules predict exactly like Nathan's manual assignment.
Result 20.11.2026: 931-S7-09-00026 15/18, 922-S7-09-00003 107/110 (= 122/128 replaced slots).
"original kept" mostly means hidden parts (gaskets, centering rings, inner screws) – irrelevant.
Reference implementation only – the production code belongs in dis_render/core/materials.py
with the rules loaded from config.
"""
import bpy, sys, json, struct, re, collections, colorsys
args=sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else sys.argv[1:]; glb, blend = args[0], args[1]
data=open(glb,'rb').read(); L=struct.unpack('<I', data[12:16])[0]; g=json.loads(data[20:20+L])
mats=g['materials']
col=lambda i: tuple(mats[i].get('pbrMetallicRoughness',{}).get('baseColorFactor',[1,1,1,1])[:3])
orig={}
for n in g['nodes']:
    if 'mesh' in n:
        m=g['meshes'][n['mesh']]; orig.setdefault(m['name'], [col(p['material']) for p in m['primitives'] if 'material' in p])
SW=(0.591,0.638,0.855)
STD=re.compile(r'^(ISO|DIN|EN)\s?\d+|M\d+(\.\d+)?\s?x\s?\d+|KerbKonus|Threaded Insert|Helicoil|Screw|Schraube|Mutter|Washer|Scheibe|Name Plate|Typenschild|Feedthrough|(?<![a-z])(Contact|Pin|Nut|SMA|SHV)(?![a-z])', re.I)
def rule(name, c):
    if re.search(r'\b(Cu|Copper|Kupfer|OFHC)\b', name): return 'Copper','R1'
    if c:
        h,s,v=colorsys.rgb_to_hsv(*c); h*=360
        if (h<=20 or h>=345) and s>=0.5 and v>=0.45: return 'Copper','R2'
        if (h<=20 or h>=345) and s>=0.4 and v<0.35: return 'Copper Dark','R2'
    if STD.search(name): return 'Stainless Steel','R3'
    if re.search(r'\d{3}-S7-\d{2}-\d{5}', name) or re.search(r'Insulat|Isolat|Isolier', name, re.I): return 'Stainless Steel.001','R4'
    if c:
        h,s,v=colorsys.rgb_to_hsv(*c)
        if all(abs(a-b)<0.02 for a,b in zip(c,SW)): return 'Stainless Steel.001','R5sw'
        if v>=0.9 and s<=0.3: return '(unsicher)','R5w'
        if s<0.25: return 'Stainless Steel.001','R5g'
    return '(original)','R5'
bpy.ops.wm.open_mainfile(filepath=blend, load_ui=False)
SUF=re.compile(r'(\.\d{3})+$')
res=collections.Counter(); diffs=collections.Counter()
for o in bpy.data.collections['OBJEKT'].all_objects:
    if o.type!='MESH' or 'Cut' in o.name: continue
    key=SUF.sub('',o.data.name); cols=orig.get(key) or orig.get(SUF.sub('',o.name))
    if not cols: continue
    for i,s in enumerate(o.material_slots):
        actual=s.material.name if s.material else None
        if actual and re.fullmatch(r'mat_\d+(\.\d{3})?',actual): actual='(original)'
        c=cols[i] if i<len(cols) else None
        pred,r=rule(SUF.sub('',o.name), c)
        ok = pred==actual or (actual=='(original)')  # original kept = mostly hidden/irrelevant
        res['match' if pred==actual else ('actual kept original' if actual=='(original)' else 'differs')]+=1
        if pred!=actual and actual!='(original)': diffs[(SUF.sub('',o.name)[:45], actual, pred, r)]+=1
print(blend, dict(res))
for k,v in diffs.items(): print("   differs:", k, v)
