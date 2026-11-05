package com.cloud.bankaihub;
import android.content.*;import android.net.Uri;import android.os.Bundle;
import org.json.*;import java.io.*;import java.net.*;import java.security.*;
public final class AssetSetup {
 public static final class InstallRequired extends Exception {public InstallRequired(){super("Approve installation of the Bankai client to continue setup.");}}
 public static boolean clientReady(Context c){return c.getPackageManager().resolveContentProvider("com.cloud.projectbankai.assets",0)!=null;}
 public static volatile String progress="";
 private static String hash(File file)throws Exception{MessageDigest d=MessageDigest.getInstance("SHA-256");byte[] b=new byte[131072];try(InputStream in=new FileInputStream(file)){int n;while((n=in.read(b))!=-1)d.update(b,0,n);}StringBuilder hex=new StringBuilder();for(byte v:d.digest())hex.append(String.format("%02x",v&255));return hex.toString();}
 public static String ensure(Context context)throws Exception{
  if(!clientReady(context)){
   progress="Downloading Bankai client…";JSONObject client;try(InputStream in=context.getAssets().open("client-download.json")){ByteArrayOutputStream bytes=new ByteArrayOutputStream();byte[] b=new byte[8192];int n;while((n=in.read(b))!=-1)bytes.write(b,0,n);client=new JSONObject(bytes.toString("UTF-8"));}
   File apk=new File(context.getCacheDir(),"bankai-client.apk");long expectedSize=client.getLong("bytes");
   if(!apk.exists()||apk.length()!=expectedSize||!hash(apk).equals(client.getString("sha256"))){
    long offset=apk.exists()?apk.length():0;if(offset>=expectedSize){apk.delete();offset=0;}
    HttpURLConnection connection=(HttpURLConnection)new URL(client.getString("url")).openConnection();connection.setConnectTimeout(30000);connection.setReadTimeout(60000);if(offset>0)connection.setRequestProperty("Range","bytes="+offset+"-");int code=connection.getResponseCode();if(code!=200&&code!=206)throw new IOException("Client download returned HTTP "+code);if(code==200)offset=0;
    try(InputStream in=connection.getInputStream();OutputStream out=new FileOutputStream(apk,offset>0)){byte[] buffer=new byte[131072];long count=offset;int n;while((n=in.read(buffer))!=-1){count+=n;if(count>expectedSize)throw new IOException("Unexpected client size");out.write(buffer,0,n);progress="Downloading Bankai client — "+(count*100/expectedSize)+"%";}}finally{connection.disconnect();}
    if(apk.length()!=expectedSize||!hash(apk).equals(client.getString("sha256"))){apk.delete();throw new IOException("Client checksum mismatch. Retry setup.");}
   }
   throw new InstallRequired();
  }
  new File(context.getCacheDir(),"bankai-client.apk").delete();
  String raw;try(InputStream in=context.getAssets().open("asset-parts.json")){ByteArrayOutputStream out=new ByteArrayOutputStream();byte[] b=new byte[8192];int n;while((n=in.read(b))!=-1)out.write(b,0,n);raw=out.toString("UTF-8");}
  JSONObject manifest=new JSONObject(raw);JSONArray parts=manifest.getJSONArray("parts");android.content.SharedPreferences saved=context.getSharedPreferences("asset-setup",0);
  JSONObject inventory;try(InputStream in=context.getAssets().open("asset-inventory.json")){ByteArrayOutputStream out=new ByteArrayOutputStream();byte[] b=new byte[8192];int n;while((n=in.read(b))!=-1)out.write(b,0,n);inventory=new JSONObject(out.toString("UTF-8"));}
  File storage=new File(context.getCacheDir(),"asset-downloads");storage.mkdirs();byte[] buffer=new byte[131072];
  for(int i=0;i<parts.length();i++){
   JSONObject part=parts.getJSONObject(i);String index=String.format(java.util.Locale.ROOT,"%02d",part.getInt("index")),expected=part.getString("sha256");Bundle installed=context.getContentResolver().call(Uri.parse("content://com.cloud.projectbankai.assets"),"status",index,null);if(installed!=null&&expected.equals(installed.getString("sha256")))continue;
   progress="Checking existing game assets "+index+" / 15";Bundle check=new Bundle();check.putString("sha256",expected);check.putString("files",inventory.getJSONArray(index).toString());Bundle verified=context.getContentResolver().call(Uri.parse("content://com.cloud.projectbankai.assets"),"verify",index,check);if(verified==null||verified.containsKey("error"))throw new IOException(verified==null?"Game asset check did not respond. Update the Bankai client.":verified.getString("error"));if(verified.getBoolean("ok"))continue;
   File file=new File(storage,part.getString("file"));long expectedBytes=part.getLong("bytes");long offset=file.exists()?file.length():0;if(offset>expectedBytes){file.delete();offset=0;}
   if(offset<expectedBytes){
    progress="Downloading game assets "+index+" / 15";HttpURLConnection connection=(HttpURLConnection)new URL(manifest.getString("release")+part.getString("file")).openConnection();connection.setConnectTimeout(30000);connection.setReadTimeout(60000);connection.setRequestProperty("User-Agent","Bankai-Hub-Setup");if(offset>0)connection.setRequestProperty("Range","bytes="+offset+"-");int code=connection.getResponseCode();if(code!=200&&code!=206)throw new IOException("Asset download returned HTTP "+code+". Retry setup to resume.");if(code==200)offset=0;
    if(code==206&&!connection.getHeaderField("Content-Range").startsWith("bytes "+offset+"-"))throw new IOException("Invalid resumed download response");
    try(InputStream in=connection.getInputStream();OutputStream out=new FileOutputStream(file,offset>0)){int n;long count=offset;while((n=in.read(buffer))!=-1){count+=n;if(count>expectedBytes)throw new IOException("Asset part exceeds expected size");out.write(buffer,0,n);progress="Downloading game assets "+index+" / 15 — "+(count*100/expectedBytes)+"%";}}finally{connection.disconnect();}
   }
   if(file.length()!=expectedBytes)throw new IOException("Incomplete asset download. Retry setup to resume.");progress="Checking game assets "+index+" / 15";if(!hash(file).equals(expected)){file.delete();throw new IOException("Asset checksum mismatch. Retry setup to download this part again.");}
   progress="Installing game assets "+index+" / 15";Uri uri=Uri.parse("content://com.cloud.projectbankai.assets/part/"+index);try(InputStream in=new FileInputStream(file);OutputStream out=context.getContentResolver().openOutputStream(uri,"w")){if(out==null)throw new IOException("Could not open game installer");int n;while((n=in.read(buffer))!=-1)out.write(buffer,0,n);}
   Bundle args=new Bundle();args.putString("sha256",expected);args.putLong("expanded",part.getLong("expanded"));Bundle result=context.getContentResolver().call(Uri.parse("content://com.cloud.projectbankai.assets"),"install",index,args);if(result==null||!result.getBoolean("ok"))throw new IOException(result==null?"Game installer did not respond":result.getString("error"));
   if(!saved.edit().putString(index,expected).commit())throw new IOException("Could not save setup progress");file.delete();
  }
  saved.edit().putBoolean("complete-024",true).commit();progress="Game assets ready";return progress;
 }
}
