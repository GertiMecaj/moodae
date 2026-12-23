"""Mudae Watch — local experimental desktop application."""
import tkinter as tk
from tkinter import ttk, messagebox
import threading
import queue
import time
from collections import OrderedDict
from rules import MUDAE_ID, parse_roll, match_reason, normal_name, heart_emoji
from discord_link import DiscordLink, APIError, safe_connection_message
from roller import COMMANDS, RollBatch, run_batch

# No telemetry, token files or remote service other than Discord.
class Watcher:
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        self.link = None
        self.running = False
        self.guilds = {}
        self.active_guild = None
        self.channels = {}
        self.channels_guild = None
        self.channel_request = None
        self.roll_cancel = None
        self.cache = OrderedDict()
        self.seen = set()
        self.last_react = 0.0
        self.build()
        self.root.after(100, self.drain)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def build(self):
        r = self.root
        r.title("Mudae Watch")
        r.geometry("900x830")
        r.minsize(760, 760)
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
        self.server_box.bind("<<ComboboxSelected>>", lambda _: self.clear_channels())
        ttk.Label(box,text="Monitor connection").grid(row=4,column=0,sticky="w",columnspan=2)
        self.monitor_mode = tk.StringVar(value="REST — all text channels")
        self.monitor_box = ttk.Combobox(box,textvariable=self.monitor_mode,state="readonly",
            values=("REST — all text channels", "REST — selected Mudae channel", "Gateway — experimental"))
        self.monitor_box.grid(row=5,column=0,columnspan=2,sticky="ew",pady=(3,12))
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

        # Auto roller: explicit destination and bounded batch; no background repeat.
        roller = ttk.Frame(frame); roller.pack(fill="x", pady=(12, 0))
        ttk.Label(roller, text="Auto roller", font=("Segoe UI", 12, "bold")).grid(row=0, column=0, sticky="w", columnspan=4)
        self.channel = tk.StringVar()
        self.channel_box = ttk.Combobox(roller, textvariable=self.channel, state="readonly")
        self.channel_box.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(5,5), padx=(0,8))
        self.channel_btn = ttk.Button(roller, text="Load channels", command=self.load_channels)
        self.channel_btn.grid(row=1, column=3, sticky="ew", pady=5)
        roller.columnconfigure(2, weight=1)
        self.roll_command = tk.StringVar(value="$wa")
        self.roll_count = tk.StringVar(value="10")
        self.roll_delay = tk.StringVar(value="3")
        options=ttk.Frame(roller); options.grid(row=2, column=0,columnspan=4,sticky="ew")
        ttk.Label(options,text="Command").pack(side="left")
        ttk.Combobox(options, textvariable=self.roll_command, values=COMMANDS, state="readonly", width=7).pack(side="left", padx=(5,15))
        ttk.Label(options,text="Rolls").pack(side="left")
        ttk.Entry(options,textvariable=self.roll_count,width=5).pack(side="left",padx=(5,15))
        ttk.Label(options,text="Delay (s)").pack(side="left")
        ttk.Entry(options,textvariable=self.roll_delay,width=6).pack(side="left",padx=(5,15))
        self.roll_start_btn=ttk.Button(options,text="Start rolling",style="Accent.TButton",command=self.start_roller)
        self.roll_start_btn.pack(side="left")
        self.roll_stop_btn=ttk.Button(options,text="Stop rolling",command=self.stop_roller,state="disabled")
        self.roll_stop_btn.pack(side="left",padx=(8,0))
        self.roll_status=tk.StringVar(value="Auto roller idle")
        ttk.Label(roller,textvariable=self.roll_status,foreground="#9eaac1",wraplength=800).grid(row=3,column=0,columnspan=4,sticky="w",pady=(5,0))

        controls=ttk.Frame(frame); controls.pack(fill="x",pady=12)
        self.start_btn=ttk.Button(controls,text="Start monitoring",style="Accent.TButton",command=self.start)
        self.start_btn.pack(side="left")
        self.stop_btn=ttk.Button(controls,text="Stop",command=self.disconnect,state="disabled")
        self.stop_btn.pack(side="left",padx=8)
        self.status=tk.StringVar(value="Not connected")
        ttk.Label(controls,textvariable=self.status,foreground="#9eaac1",wraplength=500).pack(side="left",padx=5)
        ttk.Label(frame,text="Activity",font=("Segoe UI",12,"bold")).pack(anchor="w",pady=(2,5))
        self.tree=ttk.Treeview(frame,columns=("time","character","value","event"),show="headings",height=7)
        for key,label,w in [("time","Time",68),("character","Character",180),("value","Kakera",65),("event","Result",360)]:
            self.tree.heading(key,text=label); self.tree.column(key,width=w, minwidth=50, stretch=key in ("character","event"))
        self.tree.pack(fill="both",expand=True)

    def change_mode(self):
        self.stop_roller()
        if not self.dry_run.get():
            ok=messagebox.askyesno("Enable reactions?",
               "This will attempt one heart reaction per qualifying roll in the selected server using your personal account. Discord may restrict or terminate the account. Continue?")
            if not ok:
                self.dry_run.set(True)

    def log(self, name, value, result):
        self.tree.insert("",0,values=(time.strftime("%H:%M:%S"),name,value if value is not None else "—",result))
        for item in self.tree.get_children()[150:]: self.tree.delete(item)

    def clear_channels(self):
        self.stop_roller()
        self.channel_request = None
        self.channels = {}
        self.channels_guild = None
        self.channel.set("")
        self.channel_box.configure(values=())
        self.channel_btn.configure(state="normal")

    def load_channels(self):
        if self.roll_cancel is not None:
            return
        guild = self.guilds.get(self.server.get())
        token = self.token.get().strip()
        if not guild or not token:
            messagebox.showinfo("Server needed", "Load servers and select one first.")
            return
        guild_id = str(guild["id"])
        request_id = object()
        self.channel_request = request_id
        self.channel_btn.configure(state="disabled")
        self.roll_status.set("Loading channels…")
        def worker():
            try:
                channels = DiscordLink(token).guild_channels(guild_id)
                self.events.put(("channels", (request_id, guild_id, channels)))
            except Exception as err:
                self.events.put(("channel_error", (request_id, safe_connection_message(err))))
        threading.Thread(target=worker,daemon=True).start()

    def start_roller(self):
        if self.roll_cancel is not None:
            return
        guild = self.guilds.get(self.server.get())
        channel = self.channels.get(self.channel.get())
        test = self.dry_run.get()
        try:
            batch = RollBatch.parse(self.roll_command.get(), self.roll_count.get(), self.roll_delay.get())
        except ValueError as err:
            messagebox.showwarning("Invalid roll settings",str(err)); return
        if not guild or not channel or str(guild["id"]) != self.channels_guild:
            messagebox.showwarning("Select channel", "Load channels for the selected server and choose the Mudae channel."); return
        link = self.link
        if not test and (not self.running or not link or not link.can_monitor(str(channel["id"]))):
            messagebox.showwarning("Monitor offline", "Start monitoring and wait until the selected channel is readable. Select REST — selected Mudae channel to monitor one channel promptly. Test mode requires no live monitor."); return
        if not test and not messagebox.askyesno("Run roll batch?",
            f"Send {batch.count} × {batch.command} to #{channel['name']} in {guild['name']}, waiting {batch.delay:g}s between messages?"):
            return
        cancel = threading.Event()
        self.roll_cancel = cancel
        channel_id = str(channel["id"])
        self.roll_start_btn.configure(state="disabled")
        self.roll_stop_btn.configure(state="normal")
        self.channel_btn.configure(state="disabled")
        self.channel_box.configure(state="disabled")
        self.roll_status.set(("Test" if test else "Rolling") + f" 0/{batch.count}")
        def worker():
            completed, outcome = run_batch(batch, cancel,
                ready=lambda: link is not None and link.can_monitor(channel_id),
                send=lambda cmd: link.send_roll(channel_id, cmd),
                report=lambda n:self.events.put(("roll_progress", (cancel, n, batch, test))),
                test_mode=test)
            self.events.put(("roll_done", (cancel, completed, batch, outcome, test)))
        threading.Thread(target=worker, daemon=True).start()

    def stop_roller(self):
        if self.roll_cancel is not None:
            self.roll_cancel.set()
            self.roll_status.set("Stopping auto roller…")

    def load_servers(self):
        if self.running or self.roll_cancel is not None:
            return
        token=self.token.get().strip()
        if not token:
            messagebox.showinfo("Token needed","Enter your own token locally. Never share it with anyone or paste it into chat.")
            return
        self.load_btn.configure(state="disabled")
        self.status.set("Loading server list…")
        def worker():
            try:
                link=DiscordLink(token)
                self.events.put(("guilds",link.guilds()))
            except Exception as err:
                self.events.put(("load_error",safe_connection_message(err)))
        threading.Thread(target=worker,daemon=True).start()

    def start(self):
        if self.running: return
        self.stop_roller()
        guild=self.guilds.get(self.server.get())
        token=self.token.get().strip()
        try:
            threshold=int(self.threshold.get())
            assert threshold>=0
        except Exception:
            messagebox.showwarning("Invalid threshold","Use a whole number, zero or higher."); return
        if not guild or not token:
            messagebox.showwarning("Missing setup","Enter your token, load servers, then select one."); return
        mode=self.monitor_mode.get()
        target=None
        if mode=="REST — selected Mudae channel":
            channel=self.channels.get(self.channel.get())
            if not channel or self.channels_guild != str(guild["id"]):
                messagebox.showwarning("Select channel","Load channels and choose the Mudae channel in the auto roller section first."); return
            target=str(channel["id"])
        self.active_guild=str(guild["id"])
        self.link=DiscordLink(token)
        self.cache.clear(); self.seen.clear()
        self.running=True
        self.status.set("Connecting…")
        self.start_btn.configure(state="disabled"); self.load_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal"); self.server_box.configure(state="disabled"); self.token_entry.configure(state="disabled")
        self.monitor_box.configure(state="disabled")
        link=self.link
        event=lambda typ,data:self.events.put(("gateway",(link,typ,data)))
        status=lambda msg:self.events.put(("status",(link,msg)))
        if mode.startswith("REST"):
            threading.Thread(target=link.start_poll,args=(self.active_guild,target,event,status),daemon=True).start()
        else:
            threading.Thread(target=link.start,args=(event,status),daemon=True).start()

    def disconnect(self):
        self.stop_roller()
        link=self.link
        self.running=False
        self.link=None
        if link: threading.Thread(target=link.stop,daemon=True).start()
        self.active_guild=None
        self.cache.clear(); self.seen.clear()
        self.status.set("Not connected")
        self.start_btn.configure(state="normal"); self.load_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled"); self.server_box.configure(state="readonly"); self.token_entry.configure(state="normal")
        self.monitor_box.configure(state="readonly")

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
                    self.clear_channels()
                    self.load_btn.configure(state="normal")
                    self.status.set(f"{len(data)} server(s) loaded")
                elif kind=="load_error":
                    self.load_btn.configure(state="normal")
                    self.status.set("Load servers failed")
                    messagebox.showerror("Could not load servers", data + "\n\nNo account changes were made. You can share this error text; never share your credential.")
                    self.status.set(data)
                elif kind=="channels":
                    request_id, guild_id, channels=data
                    current=self.guilds.get(self.server.get())
                    if request_id is self.channel_request and current and str(current.get("id"))==guild_id:
                        self.channels={f"#{c['name']}  ({c['id']})": c for c in channels}
                        self.channels_guild=guild_id
                        self.channel_box.configure(values=list(self.channels))
                        self.channel.set("")
                        self.channel_btn.configure(state="normal")
                        self.roll_status.set(f"{len(channels)} text channel(s) loaded; choose one")
                elif kind=="channel_error":
                    request_id, msg=data
                    if request_id is self.channel_request:
                        self.channel_btn.configure(state="normal")
                        self.roll_status.set(msg)
                elif kind=="roll_progress":
                    cancel, n, batch, test=data
                    if cancel is self.roll_cancel:
                        verb="Test" if test else "Sent"
                        self.roll_status.set(f"{verb} {n}/{batch.count}")
                        self.log("Auto roller",None,f"{verb} {batch.command} ({n}/{batch.count})")
                elif kind=="roll_done":
                    cancel, n, batch, outcome, test=data
                    if cancel is self.roll_cancel:
                        self.roll_cancel=None
                        self.roll_start_btn.configure(state="normal")
                        self.roll_stop_btn.configure(state="disabled")
                        self.channel_box.configure(state="readonly")
                        self.channel_btn.configure(state="normal")
                        self.roll_status.set(f"{outcome} — {n}/{batch.count} " + ("simulated" if test else "sent"))
                        self.log("Auto roller",None,f"{outcome} ({n}/{batch.count})")
                elif kind=="gateway":
                    link,typ,msg=data
                    if link is self.link:
                        self.handle(typ,msg)
                elif kind=="status":
                    link,msg=data
                    if link is self.link:
                        if msg.startswith(("Disconnected","Polling stopped","Polling disconnected")):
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
