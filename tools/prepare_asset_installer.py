from pathlib import Path
import subprocess,xml.etree.ElementTree as ET
ROOT=Path(__file__).resolve().parents[1]
def prepare(build,app,namespace):
    java=Path('C:/Program Files/Android/openjdk/jdk-21.0.8/bin');sdk=Path('E:/MyAI/android-sdk');work=ROOT/'build/asset-installer';classes=work/'classes';dex=work/'dex'
    classes.mkdir(parents=True,exist_ok=True);dex.mkdir(exist_ok=True)
    subprocess.run([str(java/'javac.exe'),'-source','8','-target','8','-classpath',str(sdk/'platforms/android-35/android.jar'),'-d',str(classes),str(ROOT/'tools/AssetInstallProvider.java')],check=True)
    subprocess.run([str(sdk/'build-tools/35.0.0/d8.bat'),'--min-api','26','--lib',str(sdk/'platforms/android-35/android.jar'),'--output',str(dex),str(classes/'com/cloud/bankai/AssetInstallProvider.class')],check=True)
    (build/'classes6.dex').write_bytes((dex/'classes.dex').read_bytes())
    for provider in list(app.findall('provider')):
        if provider.get(namespace+'name')=='com.cloud.bankai.AssetInstallProvider':app.remove(provider)
    ET.SubElement(app,'provider',{namespace+'name':'com.cloud.bankai.AssetInstallProvider',namespace+'authorities':'com.cloud.projectbankai.assets',namespace+'exported':'true'})
