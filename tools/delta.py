from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from datetime import datetime
import hashlib, json, os, struct, sys

import re
mode,base,version = sys.argv[1:]
if not all(re.fullmatch(r'[0-9]+(?:\.[0-9]+)+',v) for v in (base,version)):
    raise ValueError('Numeric versions required')
here=Path.cwd()
old=here/f'HoldTheLift-{base}-win64.zip'
new=here/f'HoldTheLift-{version}-win64.zip'
delta=here/'changes.zip'
pack = 'HoldTheLift.pck'
names = ['Godot-Licenses.txt','HoldTheLift.exe',pack,'START-RU.txt']

def sha(data):
    return hashlib.sha256(data).hexdigest()

def ranges(data):
    assert data[:4]==b'GDPC'
    start, ptr = struct.unpack_from('<QQ',data,24)
    count, = struct.unpack_from('<I',data,ptr)
    ptr += 4
    for _ in range(count):
        n, = struct.unpack_from('<I',data,ptr)
        ptr += 4+n
        at, length = struct.unpack_from('<QQ',data,ptr)
        ptr += 36
        if length >= 4096:
            yield start+at,length

def make():
    with ZipFile(new) as z:
        if sorted(z.namelist())!=sorted(f'HoldTheLift-{version}/'+n for n in names):
            raise ValueError('Unexpected build contents')
    manifest = {}
    additions = bytearray()
    with ZipFile(old) as prev, ZipFile(new) as dest, ZipFile(delta,'w',compression=ZIP_DEFLATED) as patch:
        for name in names:
            before=prev.read(f'HoldTheLift-{base}/'+name)
            info=dest.getinfo(f'HoldTheLift-{version}/'+name)
            after=dest.read(info)
            rec=manifest[name]=dict(sha=sha(after), time=info.date_time, parts=[])
            if before==after:
                rec['parts'].append(['old',0,len(before)])
            elif name!=pack:
                rec['parts'].append(['new',len(additions),len(after)])
                additions.extend(after)
            else:
                src=memoryview(before)
                dst=memoryview(after)
                known={sha(src[a:a+n]):a for a,n in ranges(src)}
                cursor=0
                for at,n in sorted(ranges(dst)):
                    offset=known.get(sha(dst[at:at+n]))
                    if offset is None: continue
                    assert at>=cursor
                    if at>cursor:
                        rec['parts'].append(['new',len(additions),at-cursor])
                        additions.extend(dst[cursor:at])
                    rec['parts'].append(['old',offset,n])
                    cursor=at+n
                rec['parts'].append(['new',len(additions),len(after)-cursor])
                additions.extend(dst[cursor:])
                del src,dst
            del before,after
        patch.writestr('files.json',json.dumps(manifest,separators=(',',':')))
        patch.writestr('new.bin',additions)
    print('New bytes',len(additions),'delta ZIP',delta.stat().st_size,'full ZIP',new.stat().st_size)

def restore():
    target=here/'windows'/f'HoldTheLift-{version}'
    target.mkdir(parents=True,exist_ok=True)
    with ZipFile(old) as prev, ZipFile(delta) as patch:
        manifest=json.loads(patch.read('files.json'))
        chunk=memoryview(patch.read('new.bin'))
        for name in names:
            sources={'old':memoryview(prev.read(f'HoldTheLift-{base}/'+name)),'new':chunk}
            rec=manifest[name]
            file=target/name
            digest=hashlib.sha256()
            with file.open('wb') as out:
                for loc,at,n in rec['parts']:
                    block=sources[loc][at:at+n]
                    assert len(block)==n
                    out.write(block)
                    digest.update(block)
            stamp=datetime(*rec['time']).timestamp()
            os.utime(file,(stamp,stamp))
            assert digest.hexdigest()==rec['sha']
            print('restored',name,file.stat().st_size, 'OK')
            del sources,block

    with ZipFile(new,'x',compression=ZIP_DEFLATED) as out:
        for name in names:
            out.write(target/name,target.name+'/'+name)
    with ZipFile(new) as z:
        for name in names:
            if sha(z.read(target.name+'/'+name))!=manifest[name]['sha']:
                raise ValueError(name)
    digest=hashlib.file_digest(new.open('rb'),'sha256').hexdigest()
    Path(new.name+'.sha256').write_text(digest+'  '+new.name+'\n',encoding='ascii')
    print('Verified archive',digest)

if mode=='make': make()
if mode=='restore': restore()
