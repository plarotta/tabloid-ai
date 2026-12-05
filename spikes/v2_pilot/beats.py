import re,json
md=open('/mnt/project-files/v2/pilot/storyboards.md').read()
beats=[];cur=None
for line in md.splitlines():
    m=re.match(r'### ([AB]\d) · (.+?) · ',line)
    if m: cur={'id':m.group(1),'name':m.group(2),'lines':[]};beats.append(cur);continue
    if line.startswith('## Transitions'): cur=None
    if cur and line.startswith('> '): cur['lines'].append(line[2:])
out=[]
for b in beats:
    raw=' '.join(b['lines']).replace('✂','').strip()
    # split into chunks at pause markers
    parts=re.split(r'‖([\d.]+)s‖',raw)
    chunks=[]
    for i in range(0,len(parts),2):
        txt=parts[i].strip()
        pause=float(parts[i+1]) if i+1<len(parts) else 0.0
        if txt: chunks.append({'marked':txt,'text':re.sub(r'\[([^\]]+)\]',r'\1',txt),'pause_after':pause})
        elif chunks: chunks[-1]['pause_after']+=pause
    out.append({'id':b['id'],'name':b['name'],'chunks':chunks})
json.dump(out,open('beats.json','w'),indent=1)
n=sum(len(c['text']) for b in out for c in b['chunks'])
print(n)
for b in out:
    for c in b['chunks']: print(b['id'],c['pause_after'],'|',c['text'][:90])
