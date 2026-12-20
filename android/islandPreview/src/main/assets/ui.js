const $ = x => document.querySelector(x),
  regions = ['晴芽原野', '松果森林', '泡泡水湾', '星眠山谷', '森愿树'],
  pic = ['meadow', 'forest', 'bay', 'valley', 'wishing_tree'],
  tint = ['#f4eace', '#dcead4', '#daece8', '#e6e3f0'],
  spots = ['风车坡', '林间花房', '荷叶渡口', '星空图书馆', '森愿树下']
const paths = ['M3 20V5l6-2 6 2 6-2v15l-6 2-6-2-6 2M9 3v15M15 5v15',
  'M12 21c-3-4-9-3-10-3V4q7-1 10 3 3-4 10-3v14q-7-1-10 3V7',
  'M7 5a3 3 0 1 0 .01 0M17 14a3 3 0 1 0 .01 0M7 11v4q0 3 3 3h1M17 14v-4q0-2-3-2h-1',
  'M12 2a3 3 0 1 0 .01 0M5 15a3 3 0 1 0 .01 0M19 15a3 3 0 1 0 .01 0M9 7l-4 8m14 0-4-8M8 18h8',
  'M4 4v6h6M4 10a9 9 0 1 1 0 5M12 7v5l4 2', 'M15 5l-7 7 7 7', 'M9 5l7 7-7 7', 'M4 20l1-5L17 3l4 4L9 19zM14 6l4 4',
  'M5 19C2 5 10 5 20 3q2 16-15 16zm-2 3 12-12', 'M4 11l5 5L20 5',
  'M12 22s7-8 7-13a7 7 0 1 0-14 0c0 5 7 13 7 13M12 7a2 2 0 1 0 .01 0'
]
const icon = (i, s = 19) => '<svg width="' + s + '" height="' + s +
  '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="' +
  paths[i] + '"/></svg>'
const art = (i, s = 65) => '<span class="art" style="width:' + s + 'px;height:' + s + 'px;background-position:' + ((
  i % 4) * 100 / 3) + '% ' + (Math.floor(i / 4) * 100 / 3) + '%"></span>'
const esc = x => String(x).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"',
  '&quot;')
const events = [
  [0, 1, '08:15', '风车旁的晨跑', '终点那棵树，你看得见吗？', '看得见。等我系好鞋带，一起跑吧。', '我记住了今天的起点。', '鞋带系了两遍才放心。'],
  [4, 5, '10:40', '没有花纹的饼干', '能借我一朵小雏菊吗？我想照着刻个模子。', '我带了干花书签，花瓣正好是平的。', '我的小雏菊要变成饼干了。', '书签上的花有十三片花瓣。'],
  [8, 10, '16:20', '一枚会响的石头', '口袋里叮当响的，是什么？', '是河边的石头。你听，两颗敲起来像不像车铃？', '下回带一只旧车铃来，和他比一比。', '今天第一次有人问我，石头听起来像什么。'],
  [13, 12, '19:10', '雨天也能借的书', '这把伞上怎么还贴着借书条？', '伞也能借。逾期就罚它晒一天太阳。', '原来书架旁边还藏着一个小小的伞馆。', '他读完那张借书条，笑了好久。'],
  [9, 11, '20:15', '树下的慢问题', '在冰面上摔倒，算换了个方向吗？', '如果顺势滑了出去，我觉得算。', '下次滑冰，我要试试换个方向。', '记下来了，今天有个问题得到了回答。']
]
// All dialogue below is a fixed illustration, never an imported personal record.
let obs = false,
  tab = 'home',
  arg = 0,
  stack = [],
  area = -1,
  role = 0,
  selected = 2,
  days = 7,
  conf = {
    pair: [8, 10],
    edit: {}
  }
try {
  conf = JSON.parse(localStorage.getItem('mori-preview-v1')) || conf
} catch {}

function save() {
  try {
    localStorage.setItem('mori-preview-v1', JSON.stringify(conf))
  } catch {
    notify('当前浏览器不允许本地存储，改动仅在本次预览中生效。')
  }
}

function nav(page, a = 0, root = false) {
  if (root) stack = [];
  else stack.push([tab, arg, scrollY]);
  tab = page;
  arg = a;
  render()
}

function navigateBack() {
  if ($('#info').open) {
    $('#info').close();
    return true
  }
  if (!stack.length) {
    if (tab === 'home') return false;
    nav('home', 0, true);
    return true
  }
  let y;
  [tab, arg, y] = stack.pop();
  render(y);
  return true
}

function notify(text) {
  $('#info').innerHTML = '<h2>森屿岛</h2><div class="gap"></div>' + text +
    '<button class="wide dark" onclick="this.closest(\'dialog\').close()">知道了</button>';
  $('#info').showModal()
}
const profile = i => ({
    ...cast[i],
    ...conf.edit[i]
  }),
  name = i => esc(profile(i).name)
const views = () => '<div class="tabs"><button class="' + (!obs ? 'on' : '') +
  '" onclick="setView(false)">居民</button><button class="' + (obs ? 'on' : '') +
  '" onclick="setView(true)">上帝视角</button></div>'

function setView(v) {
  obs = v;
  if (!obs && ['rel', 'sim'].includes(tab)) nav('home', 0, true);
  else render()
}
const back = () => '<button aria-label="返回" class="round" onclick="navigateBack()">' + icon(5) + '</button>'
const title = (txt, right = '') => '<header><div class="row">' + (stack.length ? back() : '') + '<h1>' + txt +
  '</h1></div>' + right + '</header>'
const toggle = (opts, n, fn) => '<div class="tabs">' + opts.map((t, i) => '<button class="' + (i === n ? 'on' :
  '') + '" onclick="' + fn.replace('@', i) + '">' + t + '</button>').join('') + '</div>'
const goto = (t, f) => '<button class="more" onclick="' + f + '">' + t + ' ' + icon(6, 14) + '</button>'
const point = i => Math.floor(i / 4)
const face = (i, size = 56) => '<button aria-label="' + name(i) + '" onclick="nav(\'bio\',' + i + ')">' + art(i,
  size) + '</button>'
const flag = '<span class="tag">示例故事</span>'

function render(y = 0) {
  let current = {
    home: 0,
    scene: 0,
    roster: 1,
    bio: 1,
    edit: 1,
    pair: 1,
    log: 2,
    dialog: 2,
    rel: 3,
    sim: 4
  } [tab];
  $('#app').innerHTML = pages[tab]() + '<nav>' + ['小家', '居民册', '足迹', '关系', '时光'].map((s, i) => '<button class="' + (
      i === current ? 'active' : '') + '" onclick="nav(\'' + ['home', 'roster', 'log', 'rel', 'sim'][i] +
    '\',0,true)"><b>' + icon(i, 21) + '</b>' + s + '</button>').join('') + '</nav>';
  scrollTo(0, y)
}

function clock() {
  return new Date().toLocaleTimeString('zh-CN', {
    timeZone: 'Asia/Shanghai',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  })
}
setInterval(() => {
  if ($('#now')) $('#now').textContent = clock()
}, 10000)
const previewLabel = '<div class="preview">MORI ISLAND　·　界面预览</div>'

function eventrow(i) {
  let [a, b, t, what] = events[i];
  return '<button class="link listItem" onclick="nav(\'dialog\',' + i + ')"><div class="flex"><span class="time">' +
    t + '</span><div>' + art(a, 34) + art(b, 34) + '</div><div><b>' + what + '</b><br><small>' + name(a) + '、' +
    name(b) + ' · ' + spots[i] + '</small></div></div>' + icon(6, 15) + '</button>'
}
const pages = {
  home() {
    return '<header><div>' + previewLabel + '<h1>森屿岛</h1></div>' + views() + '</header><div class="map">' +
      regions.map((r, i) => '<button style="left:' + [21, 79, 21, 78, 49][i] + '%;top:' + [35, 35, 88, 88, 60][
        i] + '%" onclick="nav(\'scene\',' + i + ')">' + r + ' ›</button>').join('') +
      '</div><div class="between" style="margin:8px 20px"><small>北京时间　<span id="now">' + clock() +
      '</span>　·　晴 / 示例</small>' + goto('16 位居民', "nav(\'roster\')") +
      '</div><section><div class="between"><h2>' + name(conf.pair[0]) + '和' + name(conf.pair[1]) + '的小家</h2>' +
      goto('选搭子', "nav(\'pair\')") + '</div><div class="gap"></div><div class="pair">' + conf.pair.map((n, j) =>
        '<button onclick="nav(\'bio\',' + n + ')">' + art(n, 62) + '<div><b>' + name(n) + '</b><br><small>' + (j ?
          '心理' : '生理') + '搭子</small></div></button>').join('') +
      '</div></section><section><div class="between"><h2>' + (obs ? '全岛' : '今日') + '足迹</h2>' + flag + '</div>' + (
        obs ? [3, 2, 1] : [2, 1, 0]).map(eventrow).join('') + '</section>'
  },
  roster() {
    return title('居民手册', goto('选择搭子', "nav(\'pair\')")) + '<div class="scroll">' + ['全岛 16', ...regions.slice(0,
        4)].map((n, i) => '<button class="chip ' + (i === area + 1 ? 'on' : '') + '" onclick="area=' + (i - 1) +
        ';render()">' + n + '</button>').join('') +
      '</div><section><div class="between"><div class="sub">MORI UNIVERSITY</div><small>大一新生 · 节点草案</small></div><div class="gap"></div><div class="grid">' +
      cast.map((v, i) => area === -1 || area === point(i) ? '<button class="person" style="--t:' + tint[point(
        i)] + '" onclick="nav(\'bio\',' + i + ')"><em>' + String(i + 1).padStart(2, '0') + '</em>' + art(i, 90) +
        '<h3>' + name(i) + '　<small>' + v.en + '</small></h3><small>' + esc(profile(i).major) +
        '</small></button>' : '').join('') + '</div></section>'
  },
  bio() {
    let i = arg,
      v = profile(i);
    return '<div class="banner" style="--bg:url(' + pic[point(i)] + '.png)"><header>' + back() +
      '<span class="chip" style="background:#fffcf0db">' + icon(10, 15) + v.region +
      '</span><button class="round" aria-label="编辑" onclick="nav(\'edit\',' + i + ')">' + icon(7) +
      '</button></header><div class="hero"><div><div class="sub">' + v.en.toUpperCase() + '　/　' + v.species +
      '</div><h1>' + name(i) + '</h1><p>' + esc(v.age) + ' 岁　' + esc(v.gender) + '　大一</p><b>' + esc(v.major) +
      '</b></div>' + art(i, 151) + '</div></div><article><div class="between"><span class="small">家乡　<b>' + v
      .home + '</b></span><span class="small">生日　<b>' + esc(v.birthday) +
      '</b></span></div><div class="book row">' + icon(8) + ' <span>随身带着　<b>' + v.item +
      '</b></span></div></article><section><div class="between"><h2>人生之书</h2><span class="tag">公开节点草案 · ' + v
      .nodes.length + ' 则</span></div><div class="dots">' + v.nodes.map(o => '<div><b>' + o.stage + '</b><p>' +
        esc(o.text) + '</p></div>').join('') +
      '</div><div class="note">展示入学前的片段，完整正文不在此公开。</div><button class="wide dark" onclick="nav(\'edit\',' + i +
      ')">修改初始档案</button></section>'
  },
  edit() {
    let v = profile(arg);
    return title('初始档案') + '<section class="center">' + art(arg, 101) + '<div class="sub">' + v.en.toUpperCase() +
      '</div></section><section><label>名字<input id=nm maxlength=8 value="' + name(arg) +
      '"></label><div class="pair"><label class="grow">性别<select id=sex>' + ['男', '女', '未设定'].map(g =>
        '<option ' + (v.gender === g ? 'selected' : '') + '>' + g + '</option>').join('') +
      '</select></label><label class="grow">入学年龄<input id=age type=number min=1 max=120 value="' + v.age +
      '"></label></div><label>生日<input id=birth maxlength=10 value="' + esc(v.birthday) +
      '"></label><label>专业<input id=major maxlength=20 value="' + esc(v.major) +
      '"></label><label>希望尝试的改变<input id=change maxlength=80 value="' + esc(v.change || '') +
      '" placeholder="例如，下次试着主动打个招呼"></label><p class="note">只保存到本机预览。原始人生书保持不变。可在下方调整入学前的公开节点。</p><details><summary>编辑公开节点（本机）</summary>' +
      v.nodes.map((m, j) => '<label>' + esc(m.stage) + '<textarea id="node' + j + '" maxlength="120">' + esc(m
        .text) + '</textarea></label>').join('') +
      '</details><button class="wide dark" onclick="saveProfile()">保存预览</button><button class="wide" onclick="delete conf.edit[arg];save();render()">恢复原始档案</button></section>'
  },
  pair() {
    return title('选两位搭子') + '<section>' + toggle(['生理 · ' + name(conf.pair[0]), '心理 · ' + name(conf.pair[1])],
        role, 'role=@;render()') +
      '<div class="note">选择一位居民查看搭配，再切换上方的另一项。</div><div style="grid-template-columns:repeat(4,1fr)" class="grid">' +
      cast.map((v, i) => '<button class="person ' + (conf.pair[role] === i ? 'on' : '') + '" style="--t:' + tint[
        point(i)] + '" onclick="choose(' + i + ')">' + art(i, 59) + '<div>' + name(i) + '</div></button>').join(
        '') + '</div><button class="wide dark" onclick="save();nav(\'home\',0,true)">回到小家</button></section>'
  },
  scene() {
    let i = arg,
      [a, b, t, w, q, r] = events[i];
    return '<div class="cover" style="--bg:url(' + pic[i] + '.png)"><header>' + back() + '<div class="chip">' +
      regions[i] + '</div>' + flag + '</header><div class="bubble"><div class="name">' + name(a) + ' · ' + t +
      '</div>' + q + '</div><div class="actors">' + [a, b].map(n => '<button onclick="nav(\'bio\',' + n + ')">' +
        art(n, 108) + '<span>' + name(n) + ' ›</span></button>').join('') +
      '</div></div><div class="slab"><div class="between"><h2>' + spots[i] + '</h2>' + goto('查看对话',
        "nav(\'dialog\'," + i + ")") + '</div><p class="note">' + (i === 4 ? '全岛公共活动区' : '住户门牌 · 点击查看档案') +
      '</p><div class="pair">' + (i === 4 ? [9, 11] : [0, 1, 2, 3].map(n => i * 4 + n)).map(n =>
        '<button style="display:block;text-align:center" onclick="nav(\'bio\',' + n + ')">' + art(n, 46) +
        '<div>' + name(n) + '</div></button>').join('') + '</div><div class="gap"></div><h3>场景对话</h3>' + lines(
      i) + '</div>'
  },
  log() {
    return title('岛上足迹', views()) + '<section><div class="between"><h2>相遇的地方</h2>' + flag +
      '</div><div class="note">' + (obs ? '全岛观察 · 查看不会影响居民' : '公共场所 · 预览当天公开活动') + '</div>' + [4, 3, 2, 1, 0].map(
        eventrow).join('') + '</section>'
  },
  dialog() {
    let i = arg;
    return title('相遇记录', flag) + '<section><div class="sub">MORI　/　' + events[i][2] + '</div><h2>' + events[i][
      3] + '</h2>' + goto(spots[i], "nav(\'scene\'," + i + ")") + lines(i) + '<div class="line"></div>' +
    views() + (obs ? perspectives(i) : '<p class="note">居民只能听见公开对话。切换上帝视角可对照两本日记。</p>') + '</section>'
  },
  rel() {
    let i = selected;
    return title('关系手记', views()) + (obs ? '<div class="scroll">' + events.map(([a, b], j) =>
        '<button onclick="selected=' + j + ';render()" class="chip ' + (i === j ? 'on' : '') + '">' + name(a) +
        '与' + name(b) + '</button>').join('') + '</div><section><div class="card"><div class="between">' +
      events[i].slice(0, 2).map(n => '<div class="rel">' + face(n, 89) + '<b>' + name(n) + '</b></div>').join(
        '<div class="center"><span class="sub">↔</span><br>一次相遇<br><small>示例</small></div>') +
      '</div><div class="line"></div>' + eventrow(i) + '</div>' + perspectives(i) +
      '<p class="note">两位居民各自记住了不同的事。此处没有预先指定关系或好感分。</p></section>' : lock())
  },
  sim() {
    return title('时光模拟', views()) + (obs ?
      '<section><div class="map" style="background-image:url(wishing_tree.png);aspect-ratio:1.85;background-size:cover;margin:0"></div><div class="gap"></div><h2>另一条时间线</h2><p class="note">在独立副本中预演一段时间。这里仅计算交流场次，不调用模型。</p>' +
      toggle(['7 天', '30 天', '365 天'], [7, 30, 365].indexOf(days), 'days=[7,30,365][@];render()') +
      '<div class="card"><small>全岛最多安排</small><div class="big">' + (days * 32).toLocaleString('zh-CN') +
      ' <small>场自主交流</small></div><div class="line"></div>每日最多 32 场 · 居民自主选择<br>允许独处和拒绝，不强制用完。<p class="note">一段对话可能多次调用模型。实际费用需要服务端估算。</p></div><button class="wide dark" onclick="notify(\'本次是界面预览，未启动模拟，未使用模型额度。正式岛的记录不会改变。\')">查看预演说明</button></section>' :
      lock())
  }
}

function lock() {
  return '<section class="center"><div class="gap"></div>' + art(13, 150) +
    '<h2>切换到上帝视角</h2><p class="note">观察虚构居民的故事，或预览独立时间线。<br>用户的私人聊天和健康记录始终不可见。</p><button class="wide dark" onclick="setView(true)">只读观察</button></section>'
}

function lines(i) {
  let e = events[i];
  return [0, 1].map(k => '<div class="flex" style="margin-top:16px">' + face(e[k], 52) +
    '<div class="grow"><div class="name">' + name(e[k]) + '</div><div class="quote">' + e[4 + k] +
    '</div></div></div>').join('')
}

function perspectives(i) {
  let e = events[i];
  return '<div class="gap"></div><h2>同一刻，两本日记</h2>' + [0, 1].map(k => '<div class="book"><strong>' + name(e[k]) +
    '　·　只读示例</strong><p>' + e[k + 6] + '</p></div>').join('')
}

function choose(i) {
  if (conf.pair[1 - role] === i) {
    notify('请为两个位置选择不同的居民。');
    return
  }
  conf.pair[role] = i;
  save();
  render(scrollY)
}

function saveProfile() {
  let f = x => $('#' + x).value.trim(),
    o = {
      name: f('nm'),
      gender: f('sex'),
      age: Number(f('age')),
      birthday: f('birth'),
      major: f('major'),
      change: f('change')
    };
  if (!o.name || !o.major || !Number.isInteger(o.age) || o.age < 1 || o.age > 120 || !o.birthday) {
    notify('请填写名字、年龄、生日和专业。');
    return
  }
  o.nodes = cast[arg].nodes.map((v, i) => ({
    stage: v.stage,
    text: f('node' + i)
  }));
  if (o.nodes.some(v => !v.text)) {
    notify('请保留每条公开节点的内容。');
    return
  }
  conf.edit[arg] = o;
  save();
  navigateBack()
}
render()
