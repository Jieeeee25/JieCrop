using System;
using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Runtime.InteropServices;
using System.ComponentModel;
using System.Xml;
using System.Text;
using System.Security.Principal;

static class DriverSetup {
  const string HardwareId=@"ROOT\MTTVDD";
  const string Digest="9238068c6288e05445381e7bfb111d71e1a554d44f5f9293d5156d181c83c066";
  [StructLayout(LayoutKind.Sequential)] struct Device {public int size; public Guid type; public int instance; public IntPtr reserved;}
  [DllImport("setupapi.dll",SetLastError=true)] static extern IntPtr SetupDiGetClassDevs(ref Guid guid, IntPtr enumerator, IntPtr parent,uint flags);
  [DllImport("setupapi.dll",SetLastError=true)] static extern bool SetupDiEnumDeviceInfo(IntPtr list,uint index,ref Device d);
  [DllImport("setupapi.dll",CharSet=CharSet.Unicode,SetLastError=true)] static extern bool SetupDiGetDeviceRegistryProperty(IntPtr list,ref Device dev,int prop,out uint type,byte[] data,int size,out uint required);
  [DllImport("setupapi.dll")] static extern bool SetupDiDestroyDeviceInfoList(IntPtr list);
  static bool Present(){
    Guid cls=new Guid("4D36E968-E325-11CE-BFC1-08002BE10318");
    IntPtr list=SetupDiGetClassDevs(ref cls,IntPtr.Zero,IntPtr.Zero,2);
    if(list==new IntPtr(-1))throw new Win32Exception(Marshal.GetLastWin32Error());
    try {
      for(uint i=0;;i++){
        Device d=new Device{size=Marshal.SizeOf(typeof(Device))};
        if(!SetupDiEnumDeviceInfo(list,i,ref d)){
          int e=Marshal.GetLastWin32Error();if(e==259)return false;throw new Win32Exception(e);
        }
        byte[] raw=new byte[8192];uint t,n;
        if(SetupDiGetDeviceRegistryProperty(list,ref d,1,out t,raw,raw.Length,out n)){
          foreach(string id in Encoding.Unicode.GetString(raw,0,(int)Math.Min(n,(uint)raw.Length)).Split('\0'))
            if(String.Equals(id,HardwareId,StringComparison.OrdinalIgnoreCase))return true;
        }
      }
    } finally {SetupDiDestroyDeviceInfoList(list);}
  }
  static void Log(string msg){
    try {File.AppendAllText(Path.Combine(Path.GetTempPath(),"JieCrop-driver-install.log"),DateTime.Now.ToString("s")+" "+msg+Environment.NewLine);}catch{}
  }
  static int Main(string[] args){
    try{
      if(args.Length==1&&args[0]=="--detect")return Present()?0:10;
      if(args.Length!=3||args[0]!="--install")return 2;
      if(Present()){Log("Driver already present; no change.");return 0;}
      if(!new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(WindowsBuiltInRole.Administrator))throw new Exception("Driver install requires administrator approval.");
      int w=Int32.Parse(args[1]),h=Int32.Parse(args[2]);
      if(w<640||h<480||w>8192||h>8192)throw new Exception("Unsupported resolution");
      string zip=Path.Combine(AppDomain.CurrentDomain.BaseDirectory,"vdd.zip");
      using(var sha=SHA256.Create())using(var stream=File.OpenRead(zip)){
        string actual=BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
        if(actual!=Digest)throw new Exception("Driver archive integrity check failed.");
      }
      string dir=Path.Combine(Path.GetPathRoot(Environment.SystemDirectory),"VirtualDisplayDriver");
      if(Directory.Exists(dir))throw new Exception("Existing driver folder; not overwritten. Check previous driver installation.");
      using(var archive=ZipFile.OpenRead(zip)){
        string[] allowed={"MttVDD.cat","MttVDD.dll","MttVDD.inf","vdd_settings.xml"};
        if(archive.Entries.Count!=allowed.Length)throw new Exception("Unexpected driver archive contents");
        foreach(var entry in archive.Entries)if(Array.IndexOf(allowed,entry.FullName)<0)throw new Exception("Unexpected archive entry");
        Directory.CreateDirectory(dir);
        foreach(var entry in archive.Entries)entry.ExtractToFile(Path.Combine(dir,entry.FullName),false);
      }
      string xml=Path.Combine(dir,"vdd_settings.xml");
      var doc=new XmlDocument();doc.PreserveWhitespace=true;doc.Load(xml);
      var rs=doc.SelectSingleNode("/vdd_settings/resolutions");
      if(rs==null)throw new Exception("Missing driver resolution configuration");
      string xp="resolution[width='"+w+"' and height='"+h+"']";
      if(rs.SelectSingleNode(xp)==null){
        var r=doc.CreateElement("resolution");
        foreach(var v in new[]{new[]{"width",w.ToString()},new[]{"height",h.ToString()},new[]{"refresh_rate","60"}}){
          var el=doc.CreateElement(v[0]);el.InnerText=v[1];r.AppendChild(el);
        }
        rs.AppendChild(r);doc.Save(xml);
      }
      // Windows SetupAPI validates the signed driver; no test signing or policy changes.
      bool reboot=MirrorDisplaySetup.Install(Path.Combine(dir,"MttVDD.inf"));
      if(!Present())throw new Exception("Driver was not detected after installation.");
      Log("Installed signed driver; reboot="+reboot);return reboot?11:0;
    }catch(Exception e){Log(e.ToString());return 1;}
  }
}

public static class MirrorDisplaySetup {
    [StructLayout(LayoutKind.Sequential)]
    struct Device {public int size; public Guid type; public int instance; public IntPtr reserved;}
    [DllImport("setupapi.dll", SetLastError=true)]
    static extern IntPtr SetupDiCreateDeviceInfoList(ref Guid guid, IntPtr parent);
    [DllImport("setupapi.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool SetupDiCreateDeviceInfo(IntPtr list,string name,ref Guid guid,string desc,IntPtr parent,int flags,ref Device device);
    [DllImport("setupapi.dll", CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool SetupDiSetDeviceRegistryProperty(IntPtr list,ref Device device,int prop,byte[] value,int size);
    [DllImport("setupapi.dll", SetLastError=true)]
    static extern bool SetupDiCallClassInstaller(int fn,IntPtr list,ref Device device);
    [DllImport("setupapi.dll")]
    static extern bool SetupDiDestroyDeviceInfoList(IntPtr list);
    [DllImport("newdev.dll",CharSet=CharSet.Unicode, SetLastError=true)]
    static extern bool UpdateDriverForPlugAndPlayDevices(IntPtr parent,string id,string path,int flags,out bool reboot);
    static void Check(bool ok){if(!ok)throw new Win32Exception(Marshal.GetLastWin32Error());}
    public static bool Install(string inf){
        Guid cls = new Guid("4D36E968-E325-11CE-BFC1-08002BE10318");
        IntPtr list = SetupDiCreateDeviceInfoList(ref cls,IntPtr.Zero);
        Check(list!=new IntPtr(-1));
        Device dev = new Device{size=Marshal.SizeOf(typeof(Device))};
        const string id=@"Root\MttVDD";
        try{
            Check(SetupDiCreateDeviceInfo(list,"Display",ref cls,null,IntPtr.Zero,1,ref dev));
            byte[] value=System.Text.Encoding.Unicode.GetBytes(id+"\0\0");
            Check(SetupDiSetDeviceRegistryProperty(list,ref dev,1,value,value.Length));
            Check(SetupDiCallClassInstaller(0x19,list,ref dev));
            bool reboot;
            try {Check(UpdateDriverForPlugAndPlayDevices(IntPtr.Zero,id,inf,0,out reboot));}
            catch {SetupDiCallClassInstaller(5,list,ref dev);throw;}
            return reboot;
        } finally {SetupDiDestroyDeviceInfoList(list);}
    }
}
