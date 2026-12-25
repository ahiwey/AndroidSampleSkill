"""Desktop-only reader. Search terms and previews stay in the Windows UI."""
from datetime import datetime
from pathlib import Path
from collections import defaultdict
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText
import memory
from web_exports import iter_export
from store import Store, LABELS, WEB, WINDOW

ALL = '全部来源'
SOURCES = {label:key for key,label in LABELS.items()}
FONT = 'Microsoft YaHei UI'
INK = '#152e3b'
ACCENT = '#006557'
PAPER = '#f1f5f5'
MUTED = '#50656e'
def local(ts):
    return datetime.fromtimestamp(ts).strftime('%Y-%m-%d %H:%M')

def select(parent,values,width=16):
    c=ttk.Combobox(parent,values=list(values),width=width,state='readonly',font=(FONT,10))
    c.current(0)
    return c

class ArchiveApp:
    def __init__(self,root,store):
        self.root,self.store=root,store
        root.title('个人对话库 · PersonalAI')
        root.geometry('1100x720')
        root.minsize(860,520)
        root.configure(bg=PAPER)
        root.option_add('*Font',(FONT,10))
        style=ttk.Style(root)
        style.theme_use('clam')
        style.configure('.',font=(FONT,10),background=PAPER,foreground=INK)
        style.configure('TButton',padding=(11,6),background='white',bordercolor='#d2dfdf')
        style.map('TButton',background=[('active','#dde9e7')])
        style.configure('Primary.TButton',background=ACCENT,foreground='white',bordercolor=ACCENT)
        style.map('Primary.TButton',background=[('active','#005148')])
        style.configure('Treeview',rowheight=34,background='white',fieldbackground='white',borderwidth=0)
        style.configure('Treeview.Heading',padding=(4,6),font=(FONT,9,'bold'),background='#e4ecec')
        style.map('Treeview',background=[('selected','#c9e9e4')],foreground=[('selected',INK)])
        header=ttk.Frame(root,padding=(20,16,20,8))
        header.pack(fill='x')
        ttk.Label(header,text='个人对话库',font=(FONT,17,'bold')).pack(side='left')
        ttk.Label(header,text='    仅本机   /   私人归档',foreground=ACCENT).pack(side='left')
        for title,fn in [('保存网页摘录',self.paste),('导入个人导出包',self.import_file),('立即采集',self.collect)]:
            ttk.Button(header,text=title,command=fn).pack(side='right',padx=4)
        self.caption=tk.StringVar()
        ttk.Label(root,textvariable=self.caption,foreground=MUTED).pack(anchor='w',padx=22)
        bar=ttk.Frame(root,padding=(20,14))
        bar.pack(fill='x')
        self.src=select(bar,[ALL,*SOURCES],19)
        self.src.pack(side='left',ipady=4)
        self.src.bind('<<ComboboxSelected>>',self.search)
        self.q=ttk.Entry(bar,font=(FONT,11))
        self.q.pack(side='left',fill='x',expand=True,padx=10,ipady=5)
        self.q.bind('<Return>',self.search)
        root.bind('<Control-f>',lambda e:self.q.focus_set())
        ttk.Button(bar,text='搜索',style='Primary.TButton',command=self.search).pack(side='left')
        ttk.Button(bar,text='重置',command=self.reset).pack(side='left',padx=(6,0))
        main=ttk.Panedwindow(root,orient='horizontal')
        main.pack(fill='both',expand=True,padx=20)
        left=ttk.Frame(main)
        self.list=ttk.Treeview(left,columns=('date','src','text'),show='headings',selectmode='browse')
        for name,label,width in [('date','时间',98),('src','来源',112),('text','消息预览',210)]:
            self.list.heading(name,text=label,anchor='w')
            self.list.column(name,width=width,minwidth=56,stretch=name=='text')
        scroll=ttk.Scrollbar(left,command=self.list.yview)
        self.list.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y')
        self.list.pack(side='left',fill='both',expand=True)
        self.list.bind('<<TreeviewSelect>>',self.open_msg)
        main.add(left,weight=2)
        right=ttk.Frame(main)
        self.body=ScrolledText(right,font=(FONT,11),padx=20,pady=18,wrap='word',spacing2=4,
                              relief='flat',bg='white',fg=INK,state='disabled',width=40)
        self.body.pack(expand=True,fill='both')
        self.body.tag_config('meta',foreground=ACCENT,font=(FONT,10,'bold'),spacing1=8,spacing3=5)
        self.body.tag_config('focus',background='#fff3cd')
        main.add(right,weight=3)
        self.status=tk.StringVar()
        ttk.Label(root,textvariable=self.status,foreground=MUTED,padding=(21,10)).pack(anchor='w')
        self.reset()
        self.q.focus_set()
        self.version=self.store.db.execute('PRAGMA data_version').fetchone()[0]
        root.after(12000,self.refresh)

    def refresh(self):
        v=self.store.db.execute('PRAGMA data_version').fetchone()[0]
        if v!=self.version:
            self.version=v
            self.search()
        self.root.after(12000,self.refresh)

    def reset(self):
        self.q.delete(0,'end')
        self.src.current(0)
        self.search()

    def search(self,*args):
        src=SOURCES.get(self.src.get())
        stats=self.store.stats()
        count=sum(r['messages'] for k,r in stats.items() if not src or src==k)
        sessions=sum(r['sessions'] for k,r in stats.items() if not src or src==k)
        last=self.store.db.execute('SELECT ts,summary FROM job_runs ORDER BY ts DESC LIMIT 1').fetchone()
        status='尚未采集'
        if last:
            import json
            status='最近采集 '+local(last[0])
            if json.loads(last[1])['errors']:
                status+='  ·  部分文件读取失败'
        self.caption.set(f'{sessions} 个会话   ·   {count} 条消息      {status}')
        selected=self.list.selection()
        term=self.q.get().strip().lower()
        if len(term)==64 and all(c in '0123456789abcdef' for c in term):
            rows=self.store.db.execute("""SELECT message_id,session_id,source,ts,role,substr(content,1,108) AS snippet
                     FROM messages WHERE (message_id=? OR session_id=?) AND (? IS NULL OR source=?) ORDER BY ts DESC""",
                     (term,term,src,src)).fetchall()
            if rows:selected=[rows[0]['message_id']]
        else:
            rows=self.store.find(self.q.get(),src)
        self.records={r['message_id']:r for r in rows}
        self.list.delete(*self.list.get_children())
        for mid,r in self.records.items():
            who='我' if r['role']=='user' else 'AI'
            preview=' '.join(r['snippet'].split())
            self.list.insert('','end',iid=mid,values=(local(r['ts'])[5:],LABELS[r['source']],f'{who}  {preview}'))
        if selected and selected[0] in self.records:
            self.list.selection_set(selected[0])
            self.list.see(selected[0])
        else:
            self.write_help('选中左侧消息，查看会话上下文。' if rows else '当前没有匹配的消息。')
        self.status.set(f'显示最近 {len(rows)} 条匹配消息    ·    Ctrl+F 搜索    ·    支持中英文关键词、消息编号和会话编号')
    def write_help(self,text):
        self.body.configure(state='normal')
        self.body.delete('1.0','end')
        self.body.insert('end',text,'meta')
        self.body.configure(state='disabled')
    def open_msg(self,*args):
        selected=self.list.selection()
        if not selected or selected[0] not in self.records:
            return
        mid=selected[0]
        self.write_help('')
        self.body.configure(state='normal')
        mark='1.0'
        for m in self.store.session(self.records[mid]['session_id']):
            who='我的提问' if m['role']=='user' else 'AI 的回答'
            focus=m['message_id']==mid
            if focus:mark=self.body.index('end-1c')
            date=m['timestamp'][:16].replace('T',' ')
            self.body.insert('end',f'{who}    {date}   ·   {LABELS[m["source"]]}\n','meta')
            self.body.insert('end',m['content']+'\n\n','focus' if focus else ())
        self.body.configure(state='disabled')
        self.body.yview(mark)
    def collect(self):
        self.status.set('正在核对本机记录…')
        self.root.update_idletasks()
        result=memory.collect(self.store)
        self.search()
        self.status.set(f"新增 {result['added']} 条，待重试 {result['retry']} 个文件，错误 {sum(result['errors'].values())} 个。")

    def dialog(self,title):
        w=tk.Toplevel(self.root,bg=PAPER)
        w.transient(self.root)
        w.title(title)
        w.grab_set()
        box=ttk.Frame(w,padding=18)
        box.pack(fill='both',expand=True)
        src=select(box,['选择网页来源',*(LABELS[s] for s in WEB)],25)
        src.pack(anchor='w',pady=(0,9))
        return w,box,src

    def paste(self,source=None):
        w,box,src=self.dialog('保存一条本人对话')
        if source in WEB:
            src.current(WEB.index(source)+1)
            src.configure(state='disabled')
            w.title('保存本人摘录 · '+LABELS[source])
        role=select(box,['选择消息角色','我的提问','AI 的回答'],25)
        role.pack(anchor='w')
        ttk.Label(box,text='原始时间（本机时区，最近 30 天）').pack(anchor='w',pady=(12,3))
        when=ttk.Entry(box,width=28)
        when.insert(0,local(time.time()))
        when.pack(anchor='w')
        text=ScrolledText(box,width=52,height=11,wrap='word',relief='flat',padx=8,pady=8)
        text.pack(pady=12)
        text.focus_set()
        own=tk.BooleanVar()
        ttk.Checkbutton(box,variable=own,text='这是我本人的对话，已核对原始时间。').pack(anchor='w')
        def submit():
            if not src.current() or not role.current() or not own.get():
                return messagebox.showwarning('待确认','请选择来源、角色并确认归属。',parent=w)
            try:
                at=datetime.strptime(when.get().strip(),'%Y-%m-%d %H:%M').astimezone()
                req=dict(version=1,source=SOURCES[src.get()],role=['','user','assistant'][role.current()],
                         text=text.get('1.0','end-1c'),at=at.isoformat(),confirmed=own.get())
                added=memory.save_manual(self.store,req)
            except ValueError:
                return messagebox.showwarning('无法保存','请核对最近 30 天内的时间和正文。单条上限 64 KiB。',parent=w)
            w.destroy()
            self.reset()
            self.status.set('已保存到本机。' if added else '已存在相同摘录。')
        ttk.Button(box,text='保存到本机',style='Primary.TButton',command=submit).pack(anchor='e',pady=(12,0))

    def import_file(self):
        w,box,src=self.dialog('导入个人资料')
        ttk.Label(box,text='仅限本人专用资料。请勿导入共享账号的整包历史。\n支持 ZIP、JSON 和 JSONL。只列出近 30 天有日期的消息。').pack(anchor='w')
        own=tk.BooleanVar()
        ttk.Checkbutton(box,text='我确认文件只包含我本人的对话。',variable=own).pack(anchor='w',pady=8)
        choices=tk.Listbox(box,selectmode='extended',width=74,height=12,relief='flat',exportselection=False)
        state={}
        def choose():
            if not src.current() or not own.get():
                return messagebox.showwarning('待确认','请先选择来源并确认文件只含本人对话。',parent=w)
            name=filedialog.askopenfilename(parent=w,filetypes=[('对话文件','*.json *.jsonl *.zip')])
            if not name:return
            source=SOURCES[src.get()]
            try:
                now=time.time()
                rows=[r for r in iter_export(source,Path(name)) if now-WINDOW<=r['ts']<=now]
            except Exception:
                return messagebox.showwarning('读取失败','文件损坏、格式不符或超出大小限制。没有导入。',parent=w)
            groups=defaultdict(list)
            for r in rows:groups[r['session']].append(r)
            state.update(source=source,rows=rows,ids=list(groups))
            choices.delete(0,'end')
            for group in groups.values():
                sample=next((r for r in group if r['role']=='user'),group[0])
                preview=' '.join(sample['text'].split())[:34]
                choices.insert('end',f"{local(sample['ts'])}  ·  {len(group)} 条   {preview}")
            if not groups:messagebox.showinfo('无候选记录','未找到带日期的近 30 天会话。',parent=w)
        def submit():
            if not choices.curselection() or not own.get() or SOURCES.get(src.get())!=state.get('source'):
                return messagebox.showwarning('无选择','请核对来源和本人归属，并选择会话。',parent=w)
            selected={state['ids'][i] for i in choices.curselection()}
            added=memory.import_export(self.store,state['source'],state['rows'],selected,confirmed=True)
            w.destroy()
            self.reset()
            self.status.set(f'已选 {len(selected)} 个会话，新增 {added} 条消息。')
        ttk.Button(box,text='选择本机文件',command=choose).pack(anchor='w')
        choices.pack(pady=10)
        ttk.Label(box,text='按住 Ctrl 或 Shift 多选，默认不选中任何会话。').pack(anchor='w')
        ttk.Button(box,text='仅导入选中会话',style='Primary.TButton',command=submit).pack(anchor='e',pady=(8,0))

if __name__=='__main__':
    import sys
    root=tk.Tk()
    root.withdraw()
    root.report_callback_exception=lambda *args:messagebox.showerror('本机归档','无法完成操作，请检查本机存储和文件格式。')
    try:
        with Store() as store:
            store.restore()
            store.flush()
            app=ArchiveApp(root,store)
            root.deiconify()
            if len(sys.argv)==3 and sys.argv[1]=='--clip' and sys.argv[2] in WEB:
                root.after(100,app.paste,sys.argv[2])
            root.mainloop()
    except Exception:
        messagebox.showerror('本机归档','无法打开归档。请保留 PrivateData，先核对索引和磁盘空间。')
