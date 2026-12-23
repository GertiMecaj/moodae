"""Mudae Watch — local experimental desktop application."""
import tkinter as tk
from tkinter import ttk, messagebox
import threading
import queue
import time
from collections import OrderedDict
from rules import MUDAE_ID, parse_roll, match_reason, normal_name, heart_emoji
from discord_link import DiscordLink, APIError

# No telemetry, token files or remote service other than Discord.
class Watcher:
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        self.link = None
        self.running = False
        self.guilds = {}
        self.active_guild = None
        self.cache = OrderedDict()
        self.seen = set()
        self.last_react = 0.0
        self.build()
        self.root.after(100, self.drain)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def build(self):
        r = self.root
        r.title("Mudae Watch")
        r.geometry("820x660")
        r.minsize(690, 590)
        r.configure(bg="#151922")
        s = ttk.Style(r); s.theme_use("clam")
        s.configure(".", background="#151922", foreground="#eef0f6", font=("Segoe UI", 10))
        s.configure("TFrame", background="#151922")
        s.configure("TLabel", background="#151922", foreground="#eef0f6")
        s.configure("TCheckbutton", background="#151922", foreground="#eef0f6")
        s.configure("TEntry", fieldbackground="#252b38", foreground="#eef0f6", insertcolor="#eef0f6")
        s.configure("TCombobox", fieldbackground="#252b38", foreground="#eef0f6", selectforeground="#eef0f6", selectbackground="#252b38")
        s.map("TCombobox", fieldbackground=[("readonly", "#252b38")], foreground=[("readonly", "#eef0f6")])
        s.configure("TButton", background="#353e50", foreground="#ffffff", borderwidth=0, padding=8)
        s.map("TButton", background=[("active", "#46526b")])
        s.configure("Accent.TButton", background="#596dc9", foreground="#ffffff")
        s.map("Accent.TButton", background=[("active", "#7485db")])
        s.configure("Treeview", background="#202633", fieldbackground="#202633", foreground="#eef0f6", rowheight=29)
        s.configure("Treeview.Heading", background="#30394a", foreground="#eef0f6", padding=5)
        frame = ttk.Frame(r, padding=22); frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Mudae Watch", font=("Segoe UI", 24, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Experimental local roll monitor", foreground="#aab3c4").pack(anchor="w", pady=(1, 12))
        ttk.Label(frame, text="Personal account automation is unsupported by Discord. Use test mode first.",
                  foreground="#e7b56a", wraplength=740).pack(anchor="w", pady=(0, 12))
        box = ttk.Frame(frame); box.pack(fill="x")
        ttk.Label(box, text="Discord token (local session only)").grid(row=0, column=0, sticky="w", columnspan=2)
        self.token = tk.StringVar()
        self.token_entry = ttk.Entry(box, textvariable=self.token, show="•")
        self.token_entry.grid(row=1, column=0, sticky="ew", padx=(0,8), pady=(3,10))
        self.load_btn = ttk.Button(box,text="Load servers", command=self.load_servers)
        self.load_btn.grid(row=1,column=1,sticky="ew",pady=(3,10))
        box.columnconfigure(0, weight=1)
        ttk.Label(box,text="Server").grid(row=2,column=0,sticky="w",columnspan=2)
        self.server = tk.StringVar()
        self.server_box = ttk.Combobox(box,textvariable=self.server,state="readonly")
        self.server_box.grid(row=3,column=0,columnspan=2,sticky="ew",pady=(3,12))
        settings=ttk.Frame(frame); settings.pack(fill="x")
        self.threshold=tk.StringVar(value="500")
        self.public_wishes=tk.BooleanVar(value=True)
        self.dry_run=tk.BooleanVar(value=True)
        ttk.Label(settings,text="Kakera threshold (strictly greater than)").grid(row=0,column=0,sticky="w")
        ttk.Entry(settings,width=10,textvariable=self.threshold).grid(row=0,column=1,sticky="w",padx=10)
        ttk.Checkbutton(settings,text="Any publicly visible wish, including other players",variable=self.public_wishes).grid(row=1,column=0,columnspan=2,sticky="w",pady=6)
        ttk.Checkbutton(settings,text="Test mode — detect, don't react",variable=self.dry_run,command=self.change_mode).grid(row=2,column=0,columnspan=2,sticky="w")
        ttk.Label(frame,text="Optional local wishlist (one character per line)").pack(anchor="w",pady=(10,4))
        self.wishlist=tk.Text(frame,height=3,bg="#252b38",fg="#eef0f6",insertbackground="#eef0f6",relief="flat",font=("Segoe UI",10))
        self.wishlist.pack(fill="x")
        controls=ttk.Frame(frame); controls.pack(fill="x",pady=12)
        self.start_btn=ttk.Button(controls,text="Start monitoring",style="Accent.TButton",command=self.start)
        self.start_btn.pack(side="left")
        self.stop_btn=ttk.Button(controls,text="Stop",command=self.disconnect,state="disabled")
        self.stop_btn.pack(side="left",padx=8)
        self.status=tk.StringVar(value="Not connected")
        ttk.Label(controls,textvariable=self.status,foreground="#9eaac1").pack(side="left",padx=5)
        ttk.Label(frame,text="Activity",font=("Segoe UI",12,"bold")).pack(anchor="w",pady=(2,5))
        self.tree=ttk.Treeview(frame,columns=("time","character","value","event"),show="headings",height=7)
        for key,label,w in [("time","Time",68),("character","Character",180),("value","Kakera",65),("event","Result",360)]:
            self.tree.heading(key,text=label); self.tree.column(key,width=w, minwidth=50, stretch=key in ("character","event"))
        self.tree.pack(fill="both",expand=True)

    def change_mode(self):
        if not self.dry_run.get():
            ok=messagebox.askyesno("Enable reactions?",
               "This will attempt one heart reaction per qualifying roll in the selected server using your personal account. Discord may restrict or terminate the account. Continue?")
            if not ok:
                self.dry_run.set(True)

    def log(self, name, value, result):
        self.tree.insert("",0,values=(time.strftime("%H:%M:%S"),name,value if value is not None else "—",result))
        for item in self.tree.get_children()[150:]: self.tree.delete(item)

    def load_servers(self):
        if self.running:
            return
        token=self.token.get().strip()
        if not token:
            messagebox.showinfo("Token needed","Enter your own token locally. Never share it with anyone or paste it into chat.")
            return
        self.load_btn.configure(state="disabled")
        self.status.set("Loading server list…")
        def worker():
            link=DiscordLink(token)
            try:
                self.events.put(("guilds",link.guilds()))
            except APIError as err:
                self.events.put(("load_error",str(err)))
            except Exception:
                self.events.put(("load_error","Server list unavailable. No account changes were made."))
        threading.Thread(target=worker,daemon=True).start()

    def start(self):
        if self.running: return
        guild=self.guilds.get(self.server.get())
        token=self.token.get().strip()
        try:
            threshold=int(self.threshold.get())
            assert threshold>=0
        except Exception:
            messagebox.showwarning("Invalid threshold","Use a whole number, zero or higher."); return
        if not guild or not token:
            messagebox.showwarning("Missing setup","Enter your token, load servers, then select one."); return
        self.active_guild=str(guild["id"])
        self.link=DiscordLink(token)
        self.cache.clear(); self.seen.clear()
        self.running=True
        self.status.set("Connecting…")
        self.start_btn.configure(state="disabled"); self.load_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal"); self.server_box.configure(state="disabled"); self.token_entry.configure(state="disabled")
        link=self.link
        threading.Thread(target=link.start,args=(lambda typ,data:self.events.put(("gateway",(link,typ,data))),lambda msg:self.events.put(("status",(link,msg)))),daemon=True).start()

    def disconnect(self):
        link=self.link
        self.running=False
        self.link=None
        if link: threading.Thread(target=link.stop,daemon=True).start()
        self.active_guild=None
        self.cache.clear(); self.seen.clear()
        self.status.set("Not connected")
        self.start_btn.configure(state="normal"); self.load_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled"); self.server_box.configure(state="readonly"); self.token_entry.configure(state="normal")

    def handle(self,typ,msg):
        if not self.running: return
        mid=str(msg.get("message_id") or msg.get("id") or "")
        if not mid: return
        existing=self.cache.get(mid)
        if typ=="MESSAGE_CREATE":
            if str(msg.get("guild_id"))!=self.active_guild or str((msg.get("author") or {}).get("id"))!=MUDAE_ID: return
            self.cache[mid]=dict(msg)
            self.cache.move_to_end(mid)
            while len(self.cache)>200:
                old,_=self.cache.popitem(last=False)
                self.seen.discard((old,"matched"))
                self.seen.discard((old,"button"))
        elif not existing:
            return
        elif typ=="MESSAGE_UPDATE":
            existing.update(msg)
        elif typ=="MESSAGE_REACTION_ADD":
            if str(msg.get("user_id"))!=MUDAE_ID or not heart_emoji(msg.get("emoji") or {}): return
            existing.setdefault("reactions",[]).append({"emoji":msg["emoji"],"count":1})
        elif typ=="MESSAGE_DELETE":
            self.cache.pop(mid,None); self.seen.discard((mid,"matched")); self.seen.discard((mid,"button")); return
        self.evaluate(mid)

    def evaluate(self,mid):
        msg=self.cache.get(mid)
        if not msg: return
        roll=parse_roll(msg)
        if not roll: return
        try:
            threshold=int(self.threshold.get())
            if threshold<0: return
        except ValueError: return
        wishes={normal_name(x) for x in self.wishlist.get("1.0","end").splitlines() if x.strip()}
        reason=match_reason(roll,threshold,wishes,self.public_wishes.get())
        if not reason: return
        # Wait for Mudae's own heart reaction. Never react to arbitrary info embeds.
        if not roll.emoji:
            if roll.button and (mid,"button") not in self.seen:
                self.seen.add((mid,"button")); self.log(roll.name,roll.kakera,"Button claim — manual action needed")
                self.root.bell()
            return
        if (mid,"matched") in self.seen: return
        self.seen.add((mid,"matched"))
        self.root.bell()
        if self.dry_run.get():
            self.log(roll.name,roll.kakera,"Match (test): "+reason)
            return
        if time.monotonic()-self.last_react<1.0:
            self.log(roll.name,roll.kakera,"Skipped: one reaction per second limit")
            return
        self.last_react=time.monotonic()
        self.log(roll.name,roll.kakera,"Sending heart: "+reason)
        link=self.link
        def action():
            try:
                sent=link.react(str(msg["channel_id"]),mid,roll.emoji)
                outcome="Reaction accepted (claim not verified)" if sent else "Stopped before reaction"
                self.events.put(("action",(link,roll.name,roll.kakera,outcome)))
            except APIError as err:
                self.events.put(("action",(link,roll.name,roll.kakera,str(err))))
                if err.code in (401,403,429):
                    self.events.put(("halt",(link,"Authorization/rate limit; monitoring stopped")))
            except Exception:
                self.events.put(("action",(link,roll.name,roll.kakera,"Reaction failed; no retry")))
        threading.Thread(target=action,daemon=True).start()

    def drain(self):
        try:
            while True:
                kind, data=self.events.get_nowait()
                if kind=="guilds":
                    self.guilds={f"{x['name']}  ({x['id']})":x for x in data}
                    self.server_box.configure(values=list(self.guilds))
                    self.server.set(next(iter(self.guilds),""))
                    self.load_btn.configure(state="normal")
                    self.status.set(f"{len(data)} server(s) loaded")
                elif kind=="load_error":
                    self.load_btn.configure(state="normal"); self.status.set(data)
                elif kind=="gateway":
                    link,typ,msg=data
                    if link is self.link:
                        self.handle(typ,msg)
                elif kind=="status":
                    link,msg=data
                    if link is self.link:
                        if msg.startswith("Disconnected"):
                            self.disconnect()
                        self.status.set(msg)
                elif kind=="action":
                    link,name,value,result=data
                    if link is self.link: self.log(name,value,result)
                elif kind=="halt":
                    link,msg=data
                    if link is self.link:
                        self.disconnect(); self.status.set(msg)
        except queue.Empty:
            pass
        self.root.after(100,self.drain)

    def close(self):
        self.disconnect()
        self.token.set("")
        self.root.destroy()

if __name__=="__main__":
    root=tk.Tk(); Watcher(root); root.mainloop()
