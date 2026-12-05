import json,os,base64,requests,re,subprocess
beats=json.load(open('beats.json'))
SUB=[('Cyberpunk 2077','Cyberpunk twenty seventy-seven'),('DES','D.E.S.'),("MMLU's","M.M.L.U.'s"),('MMLU','M.M.L.U.'),('0.57','point five seven'),('0.50','point five oh'),('23.7','twenty-three point seven'),('Lumine 2','Lumine Two')]
def spoken(t):
    for a,b in SUB: t=t.replace(a,b)
    return t
key=os.environ['ELEVENLABS_API_KEY'];vid='ErXwobaYiN019PkySvjV'
settings={'stability':0.40,'similarity_boost':0.75,'style':0.30,'use_speaker_boost':True,'speed':1.1}
os.makedirs('audio',exist_ok=True)
total=0
for b in beats:
    allc=[c for c in b['chunks']]
    for i,c in enumerate(allc):
        c['spoken']=spoken(c['text'])
        prev=' '.join(x['spoken'] for x in allc[:i]) if i else ''
        nxt=allc[i+1]['text'] if i+1<len(allc) else ''
        body={'text':c['spoken'],'model_id':'eleven_multilingual_v2','voice_settings':settings}
        if prev: body['previous_text']=prev[-1000:]
        if nxt: body['next_text']=spoken(nxt)[:1000]
        r=requests.post(f'https://api.elevenlabs.io/v1/text-to-speech/{vid}/with-timestamps',headers={'xi-api-key':key},json=body,timeout=180)
        if r.status_code!=200: print('ERR',r.status_code,r.text[:300]);raise SystemExit
        d=r.json();fn=f"audio/{b['id']}_{i}.mp3"
        open(fn,'wb').write(base64.b64decode(d['audio_base64']))
        c['audio']=fn;c['alignment']=d.get('alignment')
        dur=float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',fn]))
        c['duration']=dur;total+=len(c['spoken'])
        print(b['id'],i,round(dur,2),len(c['spoken']))
json.dump(beats,open('voiced.json','w'))
print('chars',total)
