"""Build a separate, locally signed Bankai client; preserve every original APK."""
from pathlib import Path
import hashlib,json,os,secrets,shutil,subprocess,zipfile,struct,ipaddress
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
JAVA=Path('C:/Program Files/Android/openjdk/jdk-21.0.8/bin')
SDK=Path('E:/MyAI/android-sdk/build-tools/35.0.0')
APKTOOL=Path('E:/Games/Bleach-Brave-Souls/Tools/dependencies/apktool_3.0.3.jar')
PACKAGE='com.cloud.projectbankai'
ORIGINAL='com.bandainamcoent.bleach_mh_ww'
NS='{http://schemas.android.com/apk/res/android}'
def run(*args):subprocess.run([str(a) for a in args],check=True)

def main():
    config=ROOT/'runtime/transport.json'
    host=os.environ.get('BANKAI_HOST') or (json.loads(config.read_text())['host'] if config.exists() else '127.0.0.1')
    if not ipaddress.IPv4Address(host).is_private:raise ValueError('Bankai host must be a private IPv4 address')
    build=ROOT/'build/bankai-base'
    if not build.exists():run(JAVA/'java.exe','-jar',APKTOOL,'d','-s',ROOT/'client/base.apk','-o',build)
    ET.register_namespace('android',NS[1:-1])
    manifest=build/'AndroidManifest.xml'
    tree=ET.parse(manifest);root=tree.getroot();app=root.find('application')
    root.set('package',PACKAGE)
    for key in ('requiredSplitTypes','splitTypes'):root.attrib.pop(NS+key,None)
    for element in root.iter():
        for key,value in list(element.attrib.items()):
            if key==NS+'authorities' or (element.tag in ('permission','uses-permission') and key==NS+'name'):
                element.set(key,value.replace(ORIGINAL,PACKAGE))
            elif key==NS+'name' and value.startswith('.'):
                element.set(key,ORIGINAL+value)
    app.set(NS+'label','Project: Bankai')
    for activity in app.findall('activity'):
        if activity.get(NS+'name','').endswith('UnityPlayerActivity'):activity.set(NS+'label','Project: Bankai')
    app.set(NS+'usesCleartextTraffic','true')
    for element in list(app):
        if element.tag=='meta-data' and element.get(NS+'name','').startswith(('com.android.vending.splits','com.android.stamp.','com.android.vending.derived.')):
            app.remove(element)
    for provider in list(app.findall('provider')):
        if provider.get(NS+'name')=='com.cloud.bankai.DiagnosticsProvider':app.remove(provider)
    for name in ('classes5.dex','lib/arm64-v8a/libbankai_gadget.so','lib/arm64-v8a/libbankai_gadget.config.so'):
        (build/name).unlink(missing_ok=True)
    if os.environ.get('BANKAI_DIAGNOSTICS')=='1':
        from prepare_phone_diagnostics import prepare
        prepare(build,app,NS)
    from prepare_asset_installer import prepare as prepare_assets
    prepare_assets(build,app,NS)
    tree.write(manifest,encoding='utf-8',xml_declaration=True)
    # Asset packs are merged into the standalone APK. Keep their content paths.
    for source in sorted((ROOT/'client').glob('split*.apk')):
        with zipfile.ZipFile(source) as archive:
            for member in archive.infolist():
                name=member.filename
                if name.startswith(('assets/','lib/')):
                    destination=build/name
                elif source.name=='split_gpdeku.apk' and name in ('classes.dex','classes2.dex'):
                    destination=build/('classes3.dex' if name=='classes.dex' else 'classes4.dex')
                else:continue
                destination.parent.mkdir(parents=True,exist_ok=True)
                data=archive.read(member)
                if destination.exists() and destination.read_bytes()!=data and name not in ('lib/arm64-v8a/libunity.so','lib/arm64-v8a/libil2cpp.so','assets/bin/Data/Managed/Metadata/global-metadata.dat','assets/bin/Data/globalgamemanagers'):
                    raise ValueError('Conflicting APK member: '+name)
                destination.write_bytes(data)
    managers=build/'assets/bin/Data/globalgamemanagers'
    # Preserve original settings bytes; the fallback Unity typetree does not
    # match this client, so HTTP policy is changed at its native reader below.
    with zipfile.ZipFile(ROOT/'client/base.apk') as archive:
        managers_data=bytearray(archive.read('assets/bin/Data/globalgamemanagers'))
    managers.write_bytes(managers_data)
    # libunity's HTTP policy check, recovered at VA 0xb076a8, consumes
    # PlayerSettings+0x2bc. Set the local build's policy to AlwaysAllowed
    # at that read; retain URL parsing, transport errors and TLS validation.
    unity=build/'lib/arm64-v8a/libunity.so'
    with zipfile.ZipFile(ROOT/'client/split_config.arm64_v8a.apk') as archive:
        unity_data=bytearray(archive.read('lib/arm64-v8a/libunity.so'))
    policy_offset=0xb076a8-0x4000
    if unity_data[policy_offset:policy_offset+4]!=bytes.fromhex('08bc42b9'):
        raise ValueError('Unsupported Unity HTTP policy reader')
    unity_data[policy_offset:policy_offset+4]=bytes.fromhex('48008052')
    unity.write_bytes(unity_data)
    native=build/'lib/arm64-v8a/libil2cpp.so'
    data=bytearray(native.read_bytes())
    # The renamed offline package cannot obtain the official Play Integrity
    # provider. Local servers authenticate their own account/session instead.
    # Keep this confined to Bankai; never alter the installed official client.
    if data[0x4a4e798:0x4a4e798+8]!=bytes.fromhex('fe0f1ef8f44f01a9'):raise ValueError('Unsupported integrity readiness method')
    if data[0x4a4da98:0x4a4da98+4]!=bytes.fromhex('17fbff17'):raise ValueError('Unsupported integrity request method')
    data[0x4a4e798:0x4a4e798+8]=bytes.fromhex('20008052c0035fd6')
    data[0x4a4da98:0x4a4da98+4]=bytes.fromhex('c0035fd6')
    # NetworkConfig.UseSSL is a recovered two-instruction constant getter.
    # This change is confined to the separately packaged local client.
    offset=0x4a22430
    expected=bytes.fromhex('20008052c0035fd6')
    if data[offset:offset+8]!=expected:raise ValueError('Unsupported native SSL getter')
    data[offset:offset+4]=bytes.fromhex('00008052')
    # Existing Home contexts can also retain Invalid. Keep nonnegative tabs;
    # let negative values fall through to the same Level default.
    offset=0x4e80a7c-0x4000
    if data[offset:offset+4]!=bytes.fromhex('02000014'):
        raise ValueError('Unsupported character-list remembered tab')
    struct.pack_into('<I',data,offset,0x36000000|(31<<19)|(2<<5))
    # Free-play may not yet have an initialized avatar link. Character icon
    # generation must skip that incomplete row instead of aborting the list.
    offset=0x4f48324-0x4000
    if data[offset:offset+4]!=bytes.fromhex('e80b00b4'):
        raise ValueError('Unsupported character icon null guard')
    struct.pack_into('<I',data,offset,0xb4000008|((((0x4f48268-0x4f48324)//4)&0x7ffff)<<5))
    # GetLoginPort: mov w0,#11890; ret, independent of remote review config.
    offset=0x4a22f38
    data[offset:offset+8]=struct.pack('<II',0x52800000|(11890<<5),0xd65f03c0)
    # LoginAPI.Connect consumes a caller-supplied SSL flag directly; changing
    # the public config getter alone does not cover its inlined caller.
    offset=0x4ebf1f8
    if data[offset:offset+4]!=bytes.fromhex('08a14039'):raise ValueError('Unsupported login transport selector')
    data[offset:offset+4]=struct.pack('<I',0x52800008)
    for va in (0x4ecb85c,0x4ecbccc):
        offset=va-0x4000
        if data[offset:offset+4]!=bytes.fromhex('08a14039'):raise ValueError('Unsupported gameplay transport selector')
        data[offset:offset+4]=struct.pack('<I',0x52800008)
    # The live service formats server IPv4 bytes as a DNS name (127-0-0-1).
    # This local call must join with dots. Redirect its literal reference and
    # its IL2CPP initialization to the existing dot literal; no global edits.
    def adrp(pc,target,register):
        delta=((target&~4095)-(pc&~4095))>>12
        return 0x90000000|((delta&3)<<29)|(((delta>>2)&0x7ffff)<<5)|register
    for pc,load,register in ((0x4a25c6c,0x4a25c70,0),(0x4a25e8c,0x4a25e98,8)):
        struct.pack_into('<I',data,pc-0x4000,adrp(pc,0x9d4df50,register))
        struct.pack_into('<I',data,load-0x4000,0xf9400000|((0xf50//8)<<10)|(register<<5)|register)
    # Reconnect code inlines the static login port instead of its getter.
    # Replace only this constructor's load/store, preserving other constants.
    struct.pack_into('<I',data,0x4a2648c,0x5280000a|(11890<<5))
    struct.pack_into('<I',data,0x4a2649c,0xb9000000|((16//4)<<10)|(12<<5)|10)
    # Free-play can open Development without the tutorial's Home context.
    # Its missing-context fallback is Invalid (-1), which renders no roster.
    # Default to Level (0), retaining remembered types when context exists.
    offset=0x4e80a80-0x4000
    if data[offset:offset+4]!=bytes.fromhex('00008012'):
        raise ValueError('Unsupported character-list default')
    data[offset:offset+4]=bytes.fromhex('00008052')
    # Unreleased units have no enhancement voice banks in this catalog.
    # Guard only their optional level-up voice calls (350/351, no callback).
    # Reuse unreachable bytes after the local-only integrity readiness return.
    from keystone import Ks,KS_ARCH_ARM64,KS_MODE_LITTLE_ENDIAN
    voice_entry=0x49a5848
    cave=0x4a527a8
    voice_offset=voice_entry-0x4000
    if data[voice_offset:voice_offset+4]!=bytes.fromhex('ff8301d1'):
        raise ValueError('Unsupported optional enhancement voice entry')
    code=Ks(KS_ARCH_ARM64,KS_MODE_LITTLE_ENDIAN).asm(f"""
        cmp w2, #350
        b.lt normal
        cmp w2, #351
        b.gt normal
        cbnz x3, normal
        adr x9, ids
        mov w10, #12
    loop:
        ldr w11, [x9], #4
        cmp w1, w11
        b.eq done
        subs w10, w10, #1
        b.ne loop
    normal:
        sub sp, sp, #0x60
        b {voice_entry+4}
    done:
        ret
    ids:
        .word 1002034,1002054,1004024,1007024,1007044,1009014
        .word 1013014,1014014,1015014,1020034,1027014,1076014
    """,addr=cave)[0]
    if len(code)>0xac-16:raise ValueError('Optional voice guard exceeds unused readiness body')
    data[cave-0x4000:cave-0x4000+len(code)]=bytes(code)
    struct.pack_into('<I',data,voice_offset,0x14000000|(((cave-voice_entry)//4)&0x3ffffff))
    # Local testing: menu unlocks are independent of story completion. Keep
    # actual stage-clear records untouched so episodes can still be tested.
    for offset,expected in ((0x4acac40,'ffc300d1fe5701a9'),(0x4d15eb8,'fe0f1df8f65701a9')):
        if data[offset:offset+8]!=bytes.fromhex(expected):raise ValueError('Unsupported story menu gate')
        data[offset:offset+8]=bytes.fromhex('20008052c0035fd6')
    for offset,expected in ((0x4ac8368,'fe0f1ef8f44f01a9'),(0x4af8b94,'fe0f1ef8f44f01a9'),(0x4af8c28,'fe4fbfa91f040071')):
        if data[offset:offset+8]!=bytes.fromhex(expected):raise ValueError('Unsupported story unlock lookup')
        data[offset:offset+8]=bytes.fromhex('000080d2c0035fd6')
    # Serialized UI LockFunctionComponent has its own direct story-clear
    # check, bypassing the shared menu utility. It returns true when locked.
    offset=0x4af6940
    if data[offset:offset+8]!=bytes.fromhex('fe0f1ff808844629'):raise ValueError('Unsupported direct UI story lock')
    data[offset:offset+8]=bytes.fromhex('00008052c0035fd6')
    # procInitialize's serialized MainStoryClear branch calls StoryUtility
    # directly rather than checkMainStoryClear. Patch only this UI call site.
    offset=0x4af6c34
    if data[offset:offset+4]!=bytes.fromhex('16b70a94'):raise ValueError('Unsupported serialized menu story-clear call')
    data[offset:offset+4]=bytes.fromhex('20008052')
    native.write_bytes(data)
    metadata=build/'assets/bin/Data/Managed/Metadata/global-metadata.dat'
    with zipfile.ZipFile(ROOT/'client/base.apk') as original_base:
        raw=bytearray(original_base.read('assets/bin/Data/Managed/Metadata/global-metadata.dat'))
    table,table_size,count,start,size,_=struct.unpack_from('<6I',raw,8)
    offsets=struct.unpack_from('<'+str(count)+'I',raw,table)
    changes={b'5trenm3pe4ner7yp.bleach-mh.channel.or.jp':host.encode(),b'.bleach-mh.channel.or.jp':b'',b'74vfx1vuqlehqqv8':f'{host}:11892'.encode(),b'yryr34htnfn5mff7':f'{host}:11892'.encode(),b'https://':b'http://',b'19374a850bd286cd705bee5dcb6cc974':b''}
    literals=[];new_offsets=[0];applied=[]
    for i in range(count-1):
        value=bytes(raw[start+offsets[i]:start+offsets[i+1]])
        if value in changes:applied.append(value.decode());value=changes[value]
        literals.append(value);new_offsets.append(new_offsets[-1]+len(value))
    merged=b''.join(literals)
    if len(merged)>size or len(applied)!=len(changes):raise ValueError('Unsupported endpoint literals')
    raw[start:start+size]=merged+b'\0'*(size-len(merged))
    struct.pack_into('<'+str(count)+'I',raw,table,*new_offsets)
    metadata.write_bytes(raw)
    keys=ROOT/'runtime/signing';keys.mkdir(parents=True,exist_ok=True)
    password=keys/'password.txt';keystore=keys/'bankai.jks'
    if not keystore.exists():
        password.write_text(secrets.token_hex(24))
        run(JAVA/'keytool.exe','-genkeypair','-keystore',keystore,'-storepass:file',password,'-keypass:file',password,'-alias','bankai','-keyalg','RSA','-keysize','3072','-validity','10000','-dname','CN=Project Bankai Local Test')
    output=ROOT/'output';output.mkdir(exist_ok=True)
    unsigned=ROOT/'build/bankai-unsigned.apk';aligned=ROOT/'build/bankai-aligned.apk'
    run(JAVA/'java.exe','-jar',APKTOOL,'b',build,'-o',unsigned)
    run(SDK/'zipalign.exe','-f','-P','16','4',unsigned,aligned)
    apk=output/os.environ.get('BANKAI_APK_NAME','Project-Bankai.apk')
    run(JAVA/'java.exe','-jar',SDK/'lib/apksigner.jar','sign','--ks',keystore,'--ks-pass','file:'+str(password),'--out',apk,aligned)
    run(JAVA/'java.exe','-jar',SDK/'lib/apksigner.jar','verify',apk)
    report={'package':PACKAGE,'label':'Project: Bankai','apk':str(apk),'sha256':hashlib.file_digest(apk.open('rb'),'sha256').hexdigest(),'original_inputs_modified':False,'local_login_verified':False}
    (output/(apk.stem+'-build.json')).write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report))
if __name__=='__main__':main()
