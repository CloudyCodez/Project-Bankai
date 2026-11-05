"""Package Bankai's existing server for the Android foreground-service Hub."""
import os,subprocess,zipfile,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
HUB=ROOT/'AndroidHub'
def main():
    dest=HUB/'app/src/main/assets/runtime.zip';dest.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        for base in ('server','assets/recovered-master'):
            for f in (ROOT/base).rglob('*'):
                if f.is_file() and '__pycache__' not in f.parts and not f.name.startswith('test'):z.write(f,f.relative_to(ROOT).as_posix())
        z.write(ROOT/'research/master-table-catalog.json','research/master-table-catalog.json')
        for name in ('catalog_0.0.0.hash','catalog_0.0.0.bin'):
            path='assets/phone-external/files/com.unity.addressables/'+name
            z.write(ROOT/path,path)
    env=os.environ.copy();env['JAVA_HOME']='C:/Program Files/Android/openjdk/jdk-21.0.8'
    gradle=next((Path.home()/'.gradle/wrapper/dists/gradle-8.14.3-bin').glob('*/gradle-8.14.3/bin/gradle.bat'))
    subprocess.run([str(gradle),'-p',str(HUB),':app:assembleDebug','--console=plain','--no-daemon'],env=env,check=True)
    shutil.copy2(HUB/'app/build/outputs/apk/debug/app-debug.apk',ROOT/'output/Bankai-Hub.apk')
if __name__=='__main__':main()
