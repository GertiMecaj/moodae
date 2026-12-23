"""Mudae Watch — local experimental desktop application."""
import tkinter as tk
from tkinter import ttk, messagebox
import threading
import queue
import time
import webbrowser
from datetime import datetime
from collections import OrderedDict
from rules import MUDAE_ID, parse_characters, match_reason, normal_name, heart_emoji
from discord_link import DiscordLink, APIError, safe_connection_message
from roller import COMMANDS, RollBatch, run_schedule
from claims import ImmediateClaims
from message_kind import CommandContext, classify_character, claimable_character, claim_reaction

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
        self.command_context=CommandContext()
        self.seen = set()
        self.claim_executor=None
        self.claim_epoch=object()
        self.character_records = OrderedDict()
        self.character_actions = {}
        self.build()
        self.root.after(25, self.drain)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def build(self):
        r = self.root
        r.title("Mudae Watch")
        r.geometry("1160x880")
        r.minsize(790, 740)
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
        self.tabs=ttk.Notebook(frame)
        self.tabs.pack(fill="both",expand=True)
        frame=ttk.Frame(self.tabs,padding=12)
        self.tabs.add(frame,text="Setup & rolling")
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

        # Auto roller: explicitly enabled hourly repeating with bounded batches.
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
        self.roll_command_box=ttk.Combobox(options,textvariable=self.roll_command,values=COMMANDS,state="readonly",width=7)
        self.roll_command_box.pack(side="left",padx=(5,15))
        ttk.Label(options,text="Rolls").pack(side="left")
        self.roll_count_entry=ttk.Entry(options,textvariable=self.roll_count,width=5)
        self.roll_count_entry.pack(side="left",padx=(5,15))
        ttk.Label(options,text="Delay (s)").pack(side="left")
        self.roll_delay_entry=ttk.Entry(options,textvariable=self.roll_delay,width=6)
        self.roll_delay_entry.pack(side="left",padx=(5,15))
        self.roll_start_btn=ttk.Button(options,text="Start rolling",style="Accent.TButton",command=self.start_roller)
        self.roll_start_btn.pack(side="left")
        self.roll_stop_btn=ttk.Button(options,text="Stop rolling",command=self.stop_roller,state="disabled")
        self.roll_stop_btn.pack(side="left",padx=(8,0))
        self.repeat_hourly=tk.BooleanVar(value=False)
        self.repeat_check=ttk.Checkbutton(roller,text="Repeat every hour until stopped",variable=self.repeat_hourly)
        self.repeat_check.grid(row=3,column=0,columnspan=4,sticky="w",pady=(8,0))
        self.roll_status=tk.StringVar(value="Auto roller idle")
        ttk.Label(roller,textvariable=self.roll_status,foreground="#9eaac1",wraplength=800).grid(row=4,column=0,columnspan=4,sticky="w",pady=(5,0))

        controls=ttk.Frame(frame); controls.pack(fill="x",pady=12)
        self.start_btn=ttk.Button(controls,text="Start monitoring",style="Accent.TButton",command=self.start)
        self.start_btn.pack(side="left")
        self.stop_btn=ttk.Button(controls,text="Stop",command=self.disconnect,state="disabled")
        self.stop_btn.pack(side="left",padx=8)
        self.status=tk.StringVar(value="Not connected")
        ttk.Label(controls,textvariable=self.status,foreground="#9eaac1",wraplength=500).pack(side="left",padx=5)
        notebook=self.tabs
        characters=ttk.Frame(notebook,padding=(5,8)); notebook.add(characters,text="Characters")
        self.character_page=characters
        activity=ttk.Frame(notebook,padding=(5,8)); notebook.add(activity,text="Activity")
        table_head=ttk.Frame(characters); table_head.pack(fill="x",pady=(0,4))
        self.character_count=tk.StringVar(value="0 characters detected")
        ttk.Label(table_head,textvariable=self.character_count).pack(side="left",padx=(4,8))
        ttk.Label(table_head,textvariable=self.roll_status,foreground="#9eaac1").pack(side="left",padx=(8,8))
        ttk.Button(table_head,text="Clear table",command=self.clear_character_table).pack(side="right",padx=(4,0))
        ttk.Button(table_head,text="View details",command=self.show_character_details).pack(side="right")
        grid=ttk.Frame(characters); grid.pack(fill="both",expand=True)
        columns=("time","name","series","kakera","wished","ownership","channel","type","decision","claims","likes","control")
        self.character_tree=ttk.Treeview(grid,columns=columns,show="headings",height=8,selectmode="browse")
        for key,label,w,minw in [("time","Time",72,60),("name","Character",170,100),("series","Series",155,100),
                             ("kakera","Kakera",75,62),("wished","Wish",80,60),("ownership","Ownership",98,70),
                             ("channel","Channel",90,70),("type","Message type",98,83),("decision","Result",205,130),
                             ("claims","Claims rank",85,70),("likes","Likes rank",85,65),("control","Claim control",100,70)]:
            self.character_tree.heading(key,text=label)
            self.character_tree.column(key,width=w,minwidth=minw,stretch=key in ("name","series","decision"),
                                       anchor="e" if key=="kakera" else "w")
        ys=ttk.Scrollbar(grid,orient="vertical",command=self.character_tree.yview)
        xs=ttk.Scrollbar(grid,orient="horizontal",command=self.character_tree.xview)
        self.character_tree.configure(yscrollcommand=ys.set,xscrollcommand=xs.set)
        grid.columnconfigure(0,weight=1); grid.rowconfigure(0,weight=1)
        self.character_tree.grid(row=0,column=0,sticky="nsew")
        ys.grid(row=0,column=1,sticky="ns"); xs.grid(row=1,column=0,sticky="ew")
        self.character_tree.bind("<Double-1>",lambda _: self.show_character_details())
        self.tree=ttk.Treeview(activity,columns=("time","event","result"),show="headings",height=8)
        for key,label,w in [("time","Time",75),("event","Event",180),("result","Result",450)]:
            self.tree.heading(key,text=label); self.tree.column(key,width=w,minwidth=60,stretch=key=="result")
        log_scroll=ttk.Scrollbar(activity,orient="vertical",command=self.tree.yview)
        self.tree.configure(yscrollcommand=log_scroll.set)
        log_scroll.pack(side="right",fill="y"); self.tree.pack(side="left",fill="both",expand=True)

    def change_mode(self):
        self.stop_roller()
        self.claim_epoch=object()  # cancel queued decisions from the previous mode
        if not self.dry_run.get():
            ok=messagebox.askyesno("Enable reactions?",
               "This will attempt one heart reaction per qualifying roll in the selected server using your personal account. Discord may restrict or terminate the account. Continue?")
            if not ok:
                self.dry_run.set(True)

    def log(self, name, value, result):
        label=name if value is None else f"{name} ({value:,} kakera)"
        self.tree.insert("",0,values=(time.strftime("%H:%M:%S"),label,result))
        for item in self.tree.get_children()[150:]: self.tree.delete(item)

    def clear_character_table(self):
        self.character_records.clear()
        self.character_actions.clear()
        for iid in self.character_tree.get_children():
            self.character_tree.delete(iid)
        self.character_count.set("0 characters detected")

    def channel_label(self,channel_id):
        return next(("#"+str(c["name"]) for c in self.channels.values() if str(c["id"])==str(channel_id)),str(channel_id or "—"))

    def record_character(self, mid, roll, msg, result):
        key=f"{mid}:{roll.embed_index}"
        old=self.character_records.get(key)
        stamp=old["time"] if old else time.strftime("%H:%M:%S")
        if not old and msg.get("timestamp"):
            try: stamp=datetime.fromisoformat(str(msg["timestamp"]).replace("Z","+00:00")).astimezone().strftime("%H:%M:%S")
            except (ValueError,OverflowError): pass
        wish=roll.wished_by or ("Yes" if roll.wished else "Not shown")
        ownership=roll.owner or ("Owned" if roll.owned else "Not stated")
        control=("Emoji" if roll.emoji else "Button" if roll.button else "Add 💖" if claim_reaction(msg,roll) else "Not visible")
        result=self.character_actions.get(key,result)
        message_type=classify_character(msg,roll)
        record={"time":stamp,"roll":roll,"channel":self.channel_label(msg.get("channel_id")),
                "message_type":message_type,"evidence":msg.get("_moodae_evidence"),"control":control,
                "guild_id":str(msg.get("guild_id") or ""),"channel_id":str(msg.get("channel_id") or ""),
                "message_id":mid,"result":result}
        self.character_records[key]=record
        values=(stamp,roll.name,roll.series or "—",f"{roll.kakera:,}" if roll.kakera is not None else "—",
                wish,ownership,record["channel"],message_type,result,
                f"#{roll.claims_rank:,}" if roll.claims_rank is not None else "—",
                f"#{roll.likes_rank:,}" if roll.likes_rank is not None else "—",control)
        if self.character_tree.exists(key):
            self.character_tree.item(key,values=values)
        else:
            self.character_tree.insert("",0,iid=key,values=values)
        while len(self.character_records)>1000:
            oldest,_=self.character_records.popitem(last=False)
            self.character_actions.pop(oldest,None)
            if self.character_tree.exists(oldest):
                self.character_tree.delete(oldest)
        n=len(self.character_records)
        self.character_count.set(f"{n:,} character"+("s" if n!=1 else "")+" detected")
        return key

    def set_character_result(self,key,result):
        self.character_actions[key]=result
        record=self.character_records.get(key)
        if record:
            record["result"]=result
            if self.character_tree.exists(key):
                self.character_tree.set(key,"decision",result)

    def show_character_details(self):
        selection=self.character_tree.selection()
        if not selection:
            messagebox.showinfo("Character details","Select a character row first.")
            return
        record=self.character_records.get(selection[0])
        if not record:
            return
        roll=record["roll"]
        dialog=tk.Toplevel(self.root)
        dialog.title("Character details — "+roll.name)
        dialog.geometry("650x520"); dialog.minsize(420,400)
        body=ttk.Frame(dialog,padding=18); body.pack(fill="both",expand=True)
        ttk.Label(body,text=roll.name,font=("Segoe UI",18,"bold"),wraplength=575).pack(anchor="w")
        values=[("Series",roll.series),("Kakera",f"{roll.kakera:,}" if roll.kakera is not None else None),
                ("Claims rank",f"#{roll.claims_rank:,}" if roll.claims_rank is not None else None),
                ("Likes rank",f"#{roll.likes_rank:,}" if roll.likes_rank is not None else None),
                ("Public wish",roll.wished_by or ("Visible wish" if roll.wished else "Not shown")),
                ("Owner",roll.owner or ("Owned (name not shown)" if roll.owned else "Not shown")),
                ("Claim control",record.get("control") or "Not visible"),
                ("Channel",record["channel"]),("Message type",record["message_type"]),
                ("Classification",record.get("evidence")),("Result",record["result"])]
        details=tk.Text(body,height=12,bg="#252b38",fg="#eef0f6",relief="flat",font=("Segoe UI",10),wrap="word")
        details.pack(fill="both",expand=True,pady=(9,9))
        for k,v in values:
            details.insert("end",f"{k}: {v if v is not None else '—'}\n")
        if roll.visible_text.strip():
            details.insert("end","\nVisible Mudae message:\n"+roll.visible_text.strip())
        details.configure(state="disabled")
        ids=[record["guild_id"],record["channel_id"],record["message_id"]]
        if all(x.isdigit() for x in ids):
            ttk.Button(body,text="Open Discord message",command=lambda:webbrowser.open("https://discord.com/channels/"+"/".join(ids))).pack(side="left")
        if roll.image_url and roll.image_url.startswith("https://"):
            ttk.Button(body,text="Open image",command=lambda:webbrowser.open(roll.image_url)).pack(side="left",padx=6)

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
        repeat = self.repeat_hourly.get()
        try:
            batch = RollBatch.parse(self.roll_command.get(), self.roll_count.get(), self.roll_delay.get())
        except ValueError as err:
            messagebox.showwarning("Invalid roll settings",str(err)); return
        if not guild or not channel or str(guild["id"]) != self.channels_guild:
            messagebox.showwarning("Select channel", "Load channels for the selected server and choose the Mudae channel."); return
        link = self.link
        if not test and (not self.running or not link or not link.can_monitor(str(channel["id"]))):
            messagebox.showwarning("Monitor offline", "Start monitoring and wait until the selected channel is readable. Select REST — selected Mudae channel to monitor one channel promptly. Test mode requires no live monitor."); return
        schedule_text=" The batch will repeat hourly until stopped." if repeat else ""
        if not test and not messagebox.askyesno("Run roll batch?",
            f"Send {batch.count} × {batch.command} to #{channel['name']} in {guild['name']}, waiting {batch.delay:g}s between messages?"+schedule_text):
            return
        cancel = threading.Event()
        self.roll_cancel = cancel
        channel_id = str(channel["id"])
        self.roll_start_btn.configure(state="disabled")
        self.roll_stop_btn.configure(state="normal")
        self.channel_btn.configure(state="disabled")
        self.channel_box.configure(state="disabled")
        self.repeat_check.configure(state="disabled")
        self.roll_command_box.configure(state="disabled")
        self.roll_count_entry.configure(state="disabled")
        self.roll_delay_entry.configure(state="disabled")
        self.roll_status.set(("Test" if test else "Rolling") + f" 0/{batch.count}")
        def worker():
            total, finished, outcome = run_schedule(batch, cancel,
                ready=lambda: link is not None and link.can_monitor(channel_id),
                send=lambda cmd: link.send_roll(channel_id, cmd),
                report=lambda cycle,n:self.events.put(("roll_progress",(cancel,cycle,n,batch,test))),
                completed_batch=lambda cycle,n:self.events.put(("roll_batch_done",(cancel,cycle,n,batch,test))),
                countdown=lambda seconds,cycle:self.events.put(("roll_wait",(cancel,seconds,cycle,test))),
                test_mode=test, repeat_hourly=repeat)
            self.events.put(("roll_done",(cancel,total,finished,outcome,test)))
        threading.Thread(target=worker, daemon=True).start()
        if not test:
            self.tabs.select(self.character_page)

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
        self.claim_epoch=object()
        self.claim_executor=ImmediateClaims()
        self.cache.clear(); self.seen.clear()
        self.command_context=CommandContext()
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
        self.claim_epoch=object()
        executor=self.claim_executor
        self.claim_executor=None
        if executor:
            executor.close()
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
            if str(msg.get("guild_id"))!=self.active_guild: return
            if str((msg.get("author") or {}).get("id"))!=MUDAE_ID:
                # Gateway mode only: retain category and ID of visible Mudae commands.
                self.command_context.remember(msg,msg.get("channel_id"))
                return
            msg=dict(msg)
            if not msg.get("_moodae_kind"):
                kind,evidence=self.command_context.evidence(msg,msg.get("channel_id"))
                if kind:
                    msg["_moodae_kind"]=kind; msg["_moodae_evidence"]=evidence
            self.cache[mid]=msg
            self.cache.move_to_end(mid)
            while len(self.cache)>200:
                old,_=self.cache.popitem(last=False)
                self.seen.discard((old,"matched"))
                self.seen.discard((old,"button"))
                self.seen.discard((old,"unparsed"))
        elif not existing:
            return
        elif typ=="MESSAGE_UPDATE":
            existing.update(msg)
            if not existing.get("_moodae_kind"):
                kind,evidence=self.command_context.evidence(existing,existing.get("channel_id"))
                if kind:
                    existing["_moodae_kind"]=kind; existing["_moodae_evidence"]=evidence
        elif typ=="MESSAGE_REACTION_ADD":
            if str(msg.get("user_id"))!=MUDAE_ID or not heart_emoji(msg.get("emoji") or {}): return
            existing.setdefault("reactions",[]).append({"emoji":msg["emoji"],"count":1})
        elif typ=="MESSAGE_DELETE":
            self.cache.pop(mid,None); self.seen.discard((mid,"matched")); self.seen.discard((mid,"button")); return
        self.evaluate(mid)

    def evaluate(self,mid):
        msg=self.cache.get(mid)
        if not msg: return
        rolls=parse_characters(msg)
        if not rolls:
            if (mid,"unparsed") not in self.seen:
                self.seen.add((mid,"unparsed"))
                preview=str(msg.get("content") or "").strip()
                if not preview:
                    preview=next((str(e.get("title") or (e.get("author") or {}).get("name") or e.get("description") or "").strip()
                                  for e in (msg.get("embeds") or []) if isinstance(e,dict)),"")
                self.log("Mudae message",None,"Not a recognized character: "+" ".join(preview.split())[:150] if preview else "Mudae message received without character fields")
            return
        try:
            threshold=int(self.threshold.get())
            valid=threshold>=0
        except ValueError:
            threshold=0
            valid=False
        wishes={normal_name(x) for x in self.wishlist.get("1.0","end").splitlines() if x.strip()}
        for roll in rolls:
            message_type=classify_character(msg,roll)
            reaction=claim_reaction(msg,roll)
            reason=match_reason(roll,threshold,wishes,self.public_wishes.get()) if valid else None
            if message_type=="Lookup":
                decision="Lookup — not a roll"
            elif message_type=="Unverified":
                decision="Unverified character info; no claim control"
            elif roll.owned:
                decision="Already owned"
            elif not valid:
                decision="Invalid threshold"
            elif not reason:
                decision="Not matched" if roll.kakera is not None or roll.wished else "Value or wish not shown"
            elif len(rolls)>1:
                decision="Matched — multiple characters; manual only"
            elif roll.button and not roll.emoji:
                decision="Matched — claim button; manual"
            elif reaction and not roll.emoji:
                decision="Matched — add heart immediately"
            elif not reaction:
                decision="Roll has no eligible claim control"
            else:
                decision="Matched"
            key=self.record_character(mid,roll,msg,decision)
            # All recognizable characters are displayed, independent of claim logic.
            if not reason or len(rolls)>1 or not claimable_character(msg,roll):
                continue
            if not reaction:
                if roll.button and (mid,"button") not in self.seen:
                    self.seen.add((mid,"button")); self.log(roll.name,roll.kakera,"Button claim — manual action needed")
                    self.root.bell()
                continue
            if (mid,"matched") in self.seen:
                continue
            self.seen.add((mid,"matched"))
            self.root.bell()
            if self.dry_run.get():
                outcome="Match (test): "+reason
                self.set_character_result(key,outcome)
                self.log(roll.name,roll.kakera,outcome)
                continue
            # Submit immediately to a bounded serial worker rather than imposing
            # a fixed one-second cooldown between eligible reactions.
            link=self.link
            executor=self.claim_executor
            epoch=self.claim_epoch
            detected=time.monotonic()
            label="Adding heart immediately" if not roll.emoji else "Sending heart"
            self.set_character_result(key,label+": "+reason)
            self.log(roll.name,roll.kakera,label+": "+reason)
            def action(link=link,roll=roll,key=key,msg=dict(msg),epoch=epoch,detected=detected,mid=mid):
                try:
                    if epoch is not self.claim_epoch or link is not self.link:
                        outcome="Cancelled before reaction"
                    elif time.monotonic()-detected>5.0:
                        outcome="Skipped: stale queued claim"
                    elif not link.can_monitor(str(msg["channel_id"])):
                        outcome="Skipped: monitor offline"
                    else:
                        latest=self.cache.get(mid)
                        current=parse_characters(latest) if latest else []
                        if len(current)!=1 or current[0].name!=roll.name:
                            outcome="Cancelled: character message changed or disappeared"
                        elif classify_character(latest,current[0])=="Lookup":
                            outcome="Cancelled: lookup identified"
                        elif not (target:=claim_reaction(latest,current[0])):
                            outcome="Cancelled: character no longer eligible for a reaction"
                        else:
                            sent=link.react(str(msg["channel_id"]),mid,target)
                            elapsed=round((time.monotonic()-detected)*1000)
                            outcome=f"Reaction accepted in {elapsed} ms (claim not verified)" if sent else "Stopped before reaction"
                    self.events.put(("action",(link,key,roll.name,roll.kakera,outcome)))
                except APIError as err:
                    self.events.put(("action",(link,key,roll.name,roll.kakera,str(err))))
                    if err.code in (401,403,429):
                        self.events.put(("halt",(link,"Authorization/rate limit; monitoring stopped")))
                except Exception:
                    self.events.put(("action",(link,key,roll.name,roll.kakera,"Reaction failed; no retry")))
            if not executor or not executor.submit(action):
                outcome="Skipped: claim queue busy or disconnected"
                self.set_character_result(key,outcome)
                self.log(roll.name,roll.kakera,outcome)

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
                    cancel, cycle, n, batch, test=data
                    if cancel is self.roll_cancel:
                        verb="Test" if test else "Sent"
                        self.roll_status.set(f"Batch {cycle}: {verb} {n}/{batch.count}")
                        self.log("Auto roller",None,f"Batch {cycle}: {verb} {batch.command} ({n}/{batch.count})")
                elif kind=="roll_batch_done":
                    cancel,cycle,n,batch,test=data
                    if cancel is self.roll_cancel:
                        self.log("Auto roller",None,f"Batch {cycle} completed ({n}/{batch.count})")
                elif kind=="roll_wait":
                    cancel,seconds,cycle,test=data
                    if cancel is self.roll_cancel:
                        h,rem=divmod(seconds,3600); m,sec=divmod(rem,60)
                        self.roll_status.set(f"Next {'test ' if test else ''}batch {cycle} in {h:02d}:{m:02d}:{sec:02d}")
                elif kind=="roll_done":
                    cancel,total,finished,outcome,test=data
                    if cancel is self.roll_cancel:
                        self.roll_cancel=None
                        self.roll_start_btn.configure(state="normal")
                        self.roll_stop_btn.configure(state="disabled")
                        self.channel_box.configure(state="readonly")
                        self.channel_btn.configure(state="normal")
                        self.repeat_check.configure(state="normal")
                        self.roll_command_box.configure(state="readonly")
                        self.roll_count_entry.configure(state="normal")
                        self.roll_delay_entry.configure(state="normal")
                        verb="simulated" if test else "sent"
                        self.roll_status.set(f"{outcome} — {total} {verb}, {finished} completed batch(es)")
                        self.log("Auto roller",None,f"{outcome}: {total} {verb}, {finished} completed batch(es)")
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
                    link,key,name,value,result=data
                    if link is self.link:
                        self.set_character_result(key,result)
                        self.log(name,value,result)
                elif kind=="halt":
                    link,msg=data
                    if link is self.link:
                        self.disconnect(); self.status.set(msg)
        except queue.Empty:
            pass
        self.root.after(25,self.drain)

    def close(self):
        self.disconnect()
        self.token.set("")
        self.root.destroy()

if __name__=="__main__":
    root=tk.Tk(); Watcher(root); root.mainloop()
