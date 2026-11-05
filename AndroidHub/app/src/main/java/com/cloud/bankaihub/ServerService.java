package com.cloud.bankaihub;
import android.app.*;import android.content.*;import android.os.*;import android.util.Log;
import com.chaquo.python.*;import com.chaquo.python.android.AndroidPlatform;
import java.io.*;import java.util.zip.*;
public class ServerService extends Service {
 public static volatile String status="Server stopped";
 public static volatile boolean ready=false;
 public static volatile boolean running=false;
 public static volatile String selection="";
 private PyObject runtime;private PowerManager.WakeLock wake;private boolean starting;
 public void onCreate(){super.onCreate();NotificationManager nm=getSystemService(NotificationManager.class);nm.createNotificationChannel(new NotificationChannel("server","Bankai local server",NotificationManager.IMPORTANCE_LOW));PendingIntent pi=PendingIntent.getActivity(this,0,new Intent(this,MainActivity.class),PendingIntent.FLAG_IMMUTABLE);startForeground(1,new Notification.Builder(this,"server").setContentTitle("Bankai local server").setContentText("Running on this phone").setSmallIcon(android.R.drawable.stat_notify_sync).setContentIntent(pi).build());}
 public int onStartCommand(Intent i,int flags,int id){if(starting)return START_NOT_STICKY;starting=true;running=true;final String mode=i!=null&&"vanilla".equals(i.getStringExtra("play_mode"))?"vanilla":"custom";final String profileId=i!=null?i.getStringExtra("profile_id"):"";final boolean autoLaunch=i!=null&&i.getBooleanExtra("auto_launch",false);final boolean keepAwake=i==null||i.getBooleanExtra("keep_awake",true);selection=(mode.equals("vanilla")?"Vanilla":"Custom")+" • "+(i!=null?i.getStringExtra("profile_name"):"Default");status="Starting local server…";
 new Thread(()->{try{
 if(keepAwake){wake=((PowerManager)getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK,"Bankai:Server");wake.acquire();}
 File root=new File(getFilesDir(),"runtime");root.mkdirs();
 try(ZipInputStream zin=new ZipInputStream(getAssets().open("runtime.zip"))){ZipEntry entry;byte[] b=new byte[65536];while((entry=zin.getNextEntry())!=null){File out=new File(root,entry.getName());if(!out.getCanonicalPath().startsWith(root.getCanonicalPath()+File.separator))throw new IOException("Invalid runtime path");if(entry.isDirectory()){out.mkdirs();continue;}out.getParentFile().mkdirs();try(OutputStream stream=new FileOutputStream(out)){int n;while((n=zin.read(b))!=-1)stream.write(b,0,n);}}}
 synchronized(ServerService.class){if(!Python.isStarted())Python.start(new AndroidPlatform(this));}
 runtime=Python.getInstance().getModule("phone_runtime");status=runtime.callAttr("start",root.getAbsolutePath(),mode,profileId==null?"":profileId).toString();ready=true;
 if(autoLaunch){try{Intent game=getPackageManager().getLaunchIntentForPackage("com.cloud.projectbankai");if(game!=null){game.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);startActivity(game);}}catch(Exception launchError){Log.w("BankaiHub","Automatic launch unavailable; use Launch game",launchError);}}
 }catch(Exception e){status="Server error: "+Log.getStackTraceString(e);Log.e("BankaiHub",status,e);starting=false;stopSelf();}},"BankaiStartup").start();return START_NOT_STICKY;}
 public IBinder onBind(Intent i){return null;}
 public void onDestroy(){ready=false;PyObject old=runtime;runtime=null;new Thread(()->{try{if(old!=null)old.callAttr("stop");}catch(Exception e){Log.e("BankaiHub","Stop",e);}finally{if(wake!=null&&wake.isHeld())wake.release();if(!status.startsWith("Server error"))status="Server stopped";running=false;}}).start();super.onDestroy();}
}
