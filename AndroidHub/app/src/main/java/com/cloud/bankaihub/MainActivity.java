package com.cloud.bankaihub;

import android.app.*;
import android.content.*;
import android.os.*;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.view.*;
import android.widget.*;
import com.chaquo.python.*;
import com.chaquo.python.android.AndroidPlatform;
import org.json.*;
import java.io.*;
import java.util.*;

public class MainActivity extends Activity {
 private static final int BG=0xff10121b,CARD=0xff1b2030,TEXT=0xfff4eee8,MUTED=0xffb1b5c4,ACCENT=0xffc74e45;
 private final Handler handler=new Handler();
 private JSONObject state;private String mode="custom",profileId="",tab="Play",exportSource;
 private LinearLayout page;private TextView status;private Button launch,start,stop;
 private boolean busy=false;private final List<View> locked=new ArrayList<>();
 private String directory(){return new File(getFilesDir(),"runtime").getAbsolutePath();}
 private int dp(int n){return (int)(n*getResources().getDisplayMetrics().density);}
 private GradientDrawable shape(int color){GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(16));return d;}
 private TextView text(String value,int size,int color){TextView v=new TextView(this);v.setText(value);v.setTextSize(size);v.setTextColor(color);v.setPadding(0,dp(6),0,dp(6));return v;}
 private LinearLayout column(){LinearLayout v=new LinearLayout(this);v.setOrientation(LinearLayout.VERTICAL);return v;}
 private LinearLayout card(){LinearLayout v=column();v.setPadding(dp(18),dp(14),dp(18),dp(16));v.setBackground(shape(CARD));LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,-2);p.setMargins(0,0,0,dp(14));page.addView(v,p);return v;}
 private Button button(LinearLayout parent,String label,boolean accent,Runnable action){Button b=new Button(this);b.setText(label);b.setAllCaps(false);b.setTextColor(TEXT);b.setTextSize(15);b.setBackgroundTintList(android.content.res.ColorStateList.valueOf(accent?ACCENT:0xff30384d));LinearLayout.LayoutParams p=new LinearLayout.LayoutParams(-1,dp(52));p.setMargins(0,dp(7),0,0);parent.addView(b,p);b.setOnClickListener(v->action.run());return b;}
 private void error(Exception e){android.util.Log.e("BankaiSetup","Hub operation failed",e);new AlertDialog.Builder(this).setTitle("Bankai Hub").setMessage(e.getMessage()).setPositiveButton("OK",null).show();}
 private interface Work {String run() throws Exception;}
 private interface Done {void run(String result) throws Exception;}
 private void work(Work task,Done done){if(busy)return;busy=true;update();new Thread(()->{try{String result=task.run();handler.post(()->{busy=false;try{done.run(result);}catch(Exception e){error(e);}update();});}catch(Exception e){handler.post(()->{busy=false;if(e instanceof AssetSetup.InstallRequired)installClient();else error(e);update();});}},"BankaiHubTask").start();}
 private PyObject profiles(){synchronized(ServerService.class){if(!Python.isStarted())Python.start(new AndroidPlatform(this));}return Python.getInstance().getModule("hub_profiles");}
 private JSONObject object(Object... args)throws Exception{JSONObject o=new JSONObject();for(int i=0;i<args.length;i+=2)o.put(args[i].toString(),args[i+1]);return o;}
 private JSONObject profile()throws Exception{JSONArray list=state.getJSONArray("profiles");for(int i=0;i<list.length();i++)if(list.getJSONObject(i).getString("id").equals(profileId))return list.getJSONObject(i);throw new Exception("Select a profile");}
 private void accept(String json)throws Exception{state=new JSONObject(json);profileId=state.getJSONObject("active").getString(mode);render();}
 private void edit(String action,JSONObject args){if(ServerService.running){Toast.makeText(this,"Close the game and stop the server first",Toast.LENGTH_LONG).show();return;}work(()->profiles().callAttr("edit",directory(),action,args.toString()).toString(),this::accept);}
 private Spinner spinner(LinearLayout parent,List<String> labels,int selected){Spinner s=new Spinner(this);ArrayAdapter<String> a=new ArrayAdapter<String>(this,android.R.layout.simple_spinner_item,labels){public View getView(int p,View v,ViewGroup g){TextView t=(TextView)super.getView(p,v,g);t.setTextColor(TEXT);t.setTextSize(16);t.setPadding(dp(8),dp(12),dp(8),dp(12));return t;}public View getDropDownView(int p,View v,ViewGroup g){TextView t=(TextView)super.getDropDownView(p,v,g);t.setTextColor(TEXT);t.setBackgroundColor(CARD);t.setPadding(dp(14),dp(16),dp(14),dp(16));return t;}};a.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);s.setAdapter(a);s.setSelection(selected);parent.addView(s,new LinearLayout.LayoutParams(-1,dp(56)));locked.add(s);return s;}
 public void onCreate(Bundle saved){super.onCreate(saved);getWindow().setStatusBarColor(BG);getWindow().setNavigationBarColor(BG);mode=getPreferences(0).getString("mode",getPreferences(0).getInt("play_mode",0)==1?"vanilla":"custom");render();work(()->profiles().callAttr("state",directory()).toString(),result->{accept(result);if(!getSharedPreferences("asset-setup",0).getBoolean("complete-024",false))startServer();});if(Build.VERSION.SDK_INT>=33&&checkSelfPermission("android.permission.POST_NOTIFICATIONS")!=android.content.pm.PackageManager.PERMISSION_GRANTED)requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"},7);}
 private void render(){locked.clear();launch=null;start=null;stop=null;ScrollView scroll=new ScrollView(this);scroll.setFillViewport(true);page=column();page.setPadding(dp(20),dp(22),dp(20),dp(30));page.setBackgroundColor(BG);scroll.addView(page);setContentView(scroll);
 TextView logo=text("PROJECT: BANKAI",27,TEXT);logo.setTypeface(null,Typeface.BOLD);page.addView(logo);page.addView(text("A world of your own.",14,MUTED));
 LinearLayout nav=new LinearLayout(this);for(String title:new String[]{"Play","Settings","Tools"}){Button b=new Button(this);b.setText(title);b.setAllCaps(false);b.setTextColor(TEXT);b.setBackgroundTintList(android.content.res.ColorStateList.valueOf(tab.equals(title)?ACCENT:0xff252a3b));nav.addView(b,new LinearLayout.LayoutParams(0,dp(48),1));b.setOnClickListener(v->{tab=title;render();});}page.addView(nav);
 LinearLayout server=card();status=text(ServerService.status,17,TEXT);server.addView(status);server.addView(text(ServerService.running?ServerService.selection:"Local server • runs on this phone",13,MUTED));
 if(state==null){server.addView(text("Loading your profiles…",15,MUTED));return;}
 try{
 if(tab.equals("Play")){
  start=button(server,"Start server",true,this::startServer);launch=button(server,"Launch game",false,this::launchGame);stop=button(server,"Stop server",false,()->{stopService(new Intent(this,ServerService.class));});
  LinearLayout saves=card();saves.addView(text("Choose your journey",20,TEXT));
  Spinner modes=spinner(saves,Arrays.asList("Custom — your rules","Vanilla — earned progression"),mode.equals("custom")?0:1);
  modes.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){public void onNothingSelected(AdapterView<?> p){}public void onItemSelected(AdapterView<?> p,View v,int pos,long id){String next=pos==0?"custom":"vanilla";if(!mode.equals(next)){mode=next;getPreferences(0).edit().putString("mode",mode).apply();try{profileId=state.getJSONObject("active").getString(mode);render();}catch(Exception e){error(e);}}}});
  saves.addView(text(mode.equals("custom")?"Testing supplies and options are adjustable per profile.":"Earn currencies, materials and characters as you play. Unlimited stamina; customization unlocked.",14,MUTED));
  JSONArray all=state.getJSONArray("profiles");List<String> names=new ArrayList<>(),ids=new ArrayList<>();for(int i=0;i<all.length();i++){JSONObject p=all.getJSONObject(i);if(p.getString("mode").equals(mode)){names.add(p.getString("name"));ids.add(p.getString("id"));}}
  Spinner list=spinner(saves,names,Math.max(0,ids.indexOf(profileId)));list.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){public void onNothingSelected(AdapterView<?> p){}public void onItemSelected(AdapterView<?> p,View v,int pos,long id){if(!profileId.equals(ids.get(pos)))try{edit("select",object("id",ids.get(pos)));}catch(Exception e){error(e);}}});
  locked.add(button(saves,"Create profile",false,()->nameDialog(false)));locked.add(button(saves,"Rename profile",false,()->nameDialog(true)));
  LinearLayout note=card();note.addView(text("Separate saves. Safe switching.",17,TEXT));note.addView(text("Close the game, then stop the server before changing profiles or modes. Your existing save is kept under Custom.",14,MUTED));
 }else if(tab.equals("Settings")){
  LinearLayout head=card();head.addView(text(profile().getString("name"),20,TEXT));head.addView(text(mode.equals("custom")?"Custom profile settings":"Vanilla profile settings",14,MUTED));
  JSONObject options=profile().getJSONObject("settings");
  if(mode.equals("custom")){
   LinearLayout rules=card();rules.addView(text("Make it yours",20,TEXT));
   toggle(rules,"Unlimited summon currency","Renewable stones and summon tickets", "infiniteCurrency",options,true);
   toggle(rules,"Renewable materials","Enhancement supplies, reconnaissance items, story items and furniture", "renewableMaterials",options,true);
   toggle(rules,"Max bonds","Automatically max recovered bonds on access", "autoMaxBonds",options,true);
   toggle(rules,"Grant unreleased characters","Adds the recovered four-star test roster on login", "grantUnreleased",options,true);
   rules.addView(text("Turning a grant off prevents future top-ups. It does not remove items or progress already earned. Create a profile for a clean start.",13,MUTED));
  }else{head.addView(text("Currencies, materials and characters are earned. Testing grants are unavailable in Vanilla.",14,MUTED));}
  LinearLayout common=card();common.addView(text("Launch & server",20,TEXT));toggle(common,"Launch when ready","Open the game after the server becomes healthy", "autoLaunch",options,false);toggle(common,"Keep server awake","Keep the CPU awake while the local server runs", "keepAwake",options,true);common.addView(text("Unlimited stamina and unlocked customization are enabled in both modes. Changes apply on the next server start.",13,MUTED));
 }else{
  LinearLayout files=card();files.addView(text("Saves & diagnostics",20,TEXT));files.addView(text(profile().getString("name"),14,MUTED));
  locked.add(button(files,"Export profile backup",false,()->export(false)));button(files,"Export server logs",false,()->export(true));
  button(files,"Copy server status",false,()->{android.content.ClipboardManager c=getSystemService(android.content.ClipboardManager.class);c.setPrimaryClip(ClipData.newPlainText("Bankai",ServerService.status+"\n"+ServerService.selection));Toast.makeText(this,"Status copied",Toast.LENGTH_SHORT).show();});
  LinearLayout danger=card();danger.addView(text("Manage profile",20,TEXT));danger.addView(text("Deleting removes the profile from this list. A local recovery copy is kept. You must keep one profile per mode.",14,MUTED));locked.add(button(danger,"Delete selected profile",false,this::deleteProfile));
 }
 }catch(Exception e){error(e);}update();}
 private void toggle(LinearLayout box,String title,String description,String key,JSONObject options,boolean fallback){Switch s=new Switch(this);s.setText(title);s.setTextColor(TEXT);s.setTextSize(16);s.setPadding(0,dp(10),0,dp(8));s.setChecked(options.optBoolean(key,fallback));box.addView(s);box.addView(text(description,13,MUTED));locked.add(s);s.setOnCheckedChangeListener((v,on)->{try{edit("settings",object("id",profileId,"settings",object(key,on)));}catch(Exception e){error(e);}});}
 private void nameDialog(boolean rename){if(ServerService.running)return;EditText name=new EditText(this);name.setTextColor(Color.BLACK);name.setSingleLine(true);name.setHint("Profile name");try{if(rename)name.setText(profile().getString("name"));}catch(Exception e){error(e);return;}new AlertDialog.Builder(this).setTitle(rename?"Rename profile":"New "+mode+" profile").setView(name).setNegativeButton("Cancel",null).setPositiveButton(rename?"Save":"Create",(d,w)->{try{edit(rename?"rename":"create",rename?object("id",profileId,"name",name.getText().toString()):object("mode",mode,"name",name.getText().toString()));}catch(Exception e){error(e);}}).show();}
 private void deleteProfile(){try{String name=profile().getString("name");new AlertDialog.Builder(this).setTitle("Delete "+name+"?").setMessage("This profile will leave the list. A recovery copy of its save will stay on this phone.").setNegativeButton("Keep profile",null).setPositiveButton("Delete",(d,w)->{try{edit("delete",object("id",profileId));}catch(Exception e){error(e);}}).show();}catch(Exception e){error(e);}}
 private void startServer(){AssetSetup.progress="Preparing game assets…";work(()->AssetSetup.ensure(this),r->startPreparedServer());}
 private void installClient(){getPreferences(0).edit().putBoolean("waiting-client",true).apply();if(Build.VERSION.SDK_INT>=26&&!getPackageManager().canRequestPackageInstalls()){startActivityForResult(new Intent(android.provider.Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,Uri.parse("package:"+getPackageName())),22);return;}Intent install=new Intent(Intent.ACTION_VIEW);install.setDataAndType(Uri.parse("content://com.cloud.bankaihub.installer/client.apk"),"application/vnd.android.package-archive");install.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);startActivityForResult(install,23);}
 private void startPreparedServer(){try{JSONObject p=profile();startForegroundService(new Intent(this,ServerService.class).putExtra("play_mode",mode).putExtra("profile_id",profileId).putExtra("profile_name",p.getString("name")).putExtra("auto_launch",p.getJSONObject("settings").optBoolean("autoLaunch",false)).putExtra("keep_awake",p.getJSONObject("settings").optBoolean("keepAwake",true)));}catch(Exception e){error(e);}}
 private void launchGame(){Intent game=getPackageManager().getLaunchIntentForPackage("com.cloud.projectbankai");if(game==null)new AlertDialog.Builder(this).setMessage("Install the Project: Bankai client first.").setPositiveButton("OK",null).show();else startActivity(game);}
 private void export(boolean logs){if(!logs&&ServerService.running){Toast.makeText(this,"Stop the server before exporting a save",Toast.LENGTH_LONG).show();return;}final String id=profileId;work(()->profiles().callAttr(logs?"logs":"export",logs?new Object[]{directory()}:new Object[]{directory(),id}).toString(),source->{exportSource=source;Intent save=new Intent(Intent.ACTION_CREATE_DOCUMENT);save.addCategory(Intent.CATEGORY_OPENABLE);save.setType(logs?"application/zip":"application/octet-stream");save.putExtra(Intent.EXTRA_TITLE,logs?"Bankai-logs.zip":"Bankai-"+profile().getString("name").replaceAll("[^a-zA-Z0-9_-]","_")+".sqlite3");startActivityForResult(save,11);});}
 protected void onActivityResult(int request,int result,Intent data){super.onActivityResult(request,result,data);if(request==22){if(getPackageManager().canRequestPackageInstalls())installClient();return;}if(request==23){if(AssetSetup.clientReady(this)){getPreferences(0).edit().putBoolean("waiting-client",false).apply();startServer();}return;}if(request==11&&result==RESULT_OK&&data!=null&&data.getData()!=null){Uri target=data.getData();String source=exportSource;work(()->{try(InputStream in=new FileInputStream(source);OutputStream out=getContentResolver().openOutputStream(target)){if(out==null)throw new IOException("Could not open export destination");byte[] b=new byte[65536];int n;while((n=in.read(b))!=-1)out.write(b,0,n);}return "Export saved";},r->Toast.makeText(this,r,Toast.LENGTH_LONG).show());}}
 private void update(){if(status!=null)status.setText(busy?(AssetSetup.progress.isEmpty()?"Saving changes…":AssetSetup.progress):ServerService.status);if(launch!=null)launch.setEnabled(ServerService.ready&&!busy);if(start!=null)start.setEnabled(!ServerService.running&&!busy);if(stop!=null)stop.setEnabled(ServerService.ready&&!busy);for(View v:locked)v.setEnabled(!ServerService.running&&!busy);}
 private final Runnable refresh=new Runnable(){public void run(){if(!busy&&state!=null&&getPreferences(0).getBoolean("waiting-client",false)&&AssetSetup.clientReady(MainActivity.this)){getPreferences(0).edit().putBoolean("waiting-client",false).apply();startServer();}else update();handler.postDelayed(this,700);}};
 public void onResume(){super.onResume();handler.post(refresh);}public void onPause(){handler.removeCallbacks(refresh);super.onPause();}
}
