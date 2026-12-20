import json,sys
d=json.load(sys.stdin)
print("ok",d['ok'],"| err:",d['error']); print("warn:",*d['warnings'][:8],sep="\n  ")
print("timing:",d['timing'])
q=d.get('quality')
if q: print("quality:",q)
if d.get('files'): print("files:",d['files'])
