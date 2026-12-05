import json,re
SUB=[('Cyberpunk 2077','Cyberpunk twenty seventy-seven'),('DES','D.E.S.'),("MMLU's","M.M.L.U.'s"),('MMLU','M.M.L.U.'),('0.57','point five seven'),('0.50','point five oh'),('23.7','twenty-three point seven'),('Lumine 2','Lumine Two')]
def spoken(t):
    for a,b in SUB: t=t.replace(a,b)
    return t
beats=json.load(open('voiced.json'))
out={}
for b in beats:
    off=0;anchors=[];chunks=[]
    for c in b['chunks']:
        al=c['alignment'];chars=''.join(al['characters']);st=al['character_start_times_seconds']
        assert chars==c['spoken'],(chars[:50],c['spoken'][:50])
        pos=0
        for m in re.finditer(r'\[([^\]]+)\]',c['marked']):
            w=spoken(m.group(1));i=chars.find(w,pos)
            if i<0: i=chars.find(w)
            anchors.append({'word':m.group(1),'t':round(off+st[i],3)});pos=i+1
        chunks.append({'audio':c['audio'],'start':round(off,3),'duration':c['duration']})
        off+=c['duration']+c['pause_after']
    out[b['id']]={'duration':round(off,3),'anchors':anchors,'chunks':chunks}
    print(b['id'],round(off,2),[(a['word'][:14],a['t']) for a in anchors])
json.dump(out,open('timing.json','w'),indent=1)
