"""Bundle checksum-pinned, relocatable macOS Python runtimes (build-time only)."""
import hashlib,json,pathlib,shutil,sys,tarfile,urllib.request
RELEASE='20260901'
VERSION='3.13.15'
RUNTIMES={'arm64':('aarch64','b9054a9d3d54f4cb5573d44907fddb29874b08909bde73f29f2868cf872223ee'),'x86_64':('x86_64','49f0d97f506b855eed60b74a8ac138595c5b39799a6aa5e0d7ca8abe1019a4d4')}
def bundle(destination):
    destination=pathlib.Path(destination);cache=pathlib.Path(__file__).parent/'.runtime-cache';cache.mkdir(exist_ok=True)
    manifest=[]
    for arch,(target,digest) in RUNTIMES.items():
        name=f'cpython-{VERSION}+{RELEASE}-{target}-apple-darwin-install_only.tar.gz'
        archive=cache/name;url=f'https://github.com/astral-sh/python-build-standalone/releases/download/{RELEASE}/{name.replace("+","%2B")}'
        if not archive.exists():urllib.request.urlretrieve(url,archive)
        if hashlib.sha256(archive.read_bytes()).hexdigest()!=digest:raise ValueError(f'Runtime checksum mismatch: {name}')
        out=destination/arch
        if out.exists():shutil.rmtree(out)
        out.mkdir(parents=True)
        with tarfile.open(archive) as tf:
            tf.extractall(out,filter='data')
        for p in out.rglob('__pycache__'):shutil.rmtree(p)
        manifest.append({'architecture':arch,'python':VERSION,'release':RELEASE,'url':url,'sha256':digest})
    (destination/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
if __name__=='__main__':bundle(sys.argv[1])
