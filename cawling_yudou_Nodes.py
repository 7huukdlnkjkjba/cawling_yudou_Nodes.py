import requests, re, os, base64, sys
from datetime import datetime, timedelta
from urllib.parse import urljoin, urlparse, parse_qs
from bs4 import BeautifulSoup

BASE_URL = "https://www.yudou789.top/"

# ---------------- 基础请求 ----------------

def fetch(url, referer=None, extra_headers=None):
    """抓取页面。失败打印原因并返回 None。"""
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                      '(KHTML, like Gecko) Chrome/124.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'zh-CN,zh;q=0.9',
    }
    if referer:
        headers['Referer'] = referer
    if extra_headers:
        headers.update(extra_headers)
    try:
        resp = requests.get(url, headers=headers, timeout=30, allow_redirects=True)
        resp.raise_for_status()
        # 站点多为 UTF-8；仅当服务器未声明或声明为 ISO-8859-1 时强制 UTF-8
        if not resp.encoding or resp.encoding.lower() == 'iso-8859-1':
            resp.encoding = 'utf-8'
        return resp.text
    except requests.exceptions.Timeout:
        print(f"[fetch] 超时: {url}", file=sys.stderr)
    except requests.exceptions.HTTPError as e:
        print(f"[fetch] HTTP {e.response.status_code}: {url}", file=sys.stderr)
    except requests.exceptions.ConnectionError as e:
        print(f"[fetch] 连接失败: {url} -> {e}", file=sys.stderr)
    except Exception as e:
        print(f"[fetch] 异常: {url} -> {type(e).__name__}: {e}", file=sys.stderr)
    return None


# ---------------- 首页：找文章 ----------------

def find_article_url(soup):
    """找最新的「免费精选节点」文章。先按日期匹配，匹配不到兜底取第一篇。"""
    now = datetime.now()
    # 尝试今天、昨天、前天，覆盖节假日
    date_candidates = []
    for i in range(3):
        d = now - timedelta(days=i)
        # 两种写法都试：带前导零 / 不带前导零
        date_candidates.append(d.strftime("%Y年%m月%d日"))   # 2026年11月09日
        date_candidates.append(f"{d.year}年{d.month}月{d.day}日")  # 2026年11月9日

    # 1. 精确日期匹配
    for a in soup.find_all('a', href=True):
        t = a.get_text().strip()
        if "免费精选节点" not in t:
            continue
        for dc in date_candidates:
            if dc in t:
                return a['href'], t

    # 2. 宽松日期匹配（正则 11月9日 / 11月09日）
    for a in soup.find_all('a', href=True):
        t = a.get_text().strip()
        if "免费精选节点" not in t:
            continue
        m = re.search(r'(\d{1,2})月(\d{1,2})日', t)
        if m:
            mm, dd = int(m.group(1)), int(m.group(2))
            for i in range(3):
                d = now - timedelta(days=i)
                if d.month == mm and d.day == dd:
                    return a['href'], t

    # 3. 兜底：第一篇「免费精选节点」
    for a in soup.find_all('a', href=True):
        t = a.get_text().strip()
        if "免费精选节点" in t:
            return a['href'], t

    return None, ""


# ---------------- 文章页：密码 / txt 链接 ----------------

def extract_password(soup, html):
    """从 data-secret 或正文正则提取密码。"""
    wrap = soup.find(class_='cl-noindent-wrapper')
    if wrap:
        sec = wrap.get('data-secret')
        if sec:
            try:
                return base64.b64decode(sec).decode('utf-8').strip()
            except Exception:
                pass
    m = re.search(r'(?:密码|提取码|key|pwd)[：:=]\s*([A-Za-z0-9]{3,})', html, re.I)
    return m.group(1) if m else None


def find_txt_url(soup, html):
    """在文章页找 txt 下载链接。优先 <a>，兜底全文正则。"""
    # 1. <a href> 精确以 .txt 结尾（允许 query / hash）
    for a in soup.find_all('a', href=True):
        href = a['href'].strip()
        path = re.sub(r'[?#].*$', '', href)
        if path.lower().endswith('.txt'):
            return href

    # 2. 全文正则（允许带 query）
    m = re.search(r'https?://[^\s"\'<>]+\.txt(?:\?[^\s"\'<>]*)?', html)
    if m:
        return m.group(0)

    # 3. 相对路径 txt
    m = re.search(r'href=["\']([^"\']+\.txt(?:\?[^"\']*)?)["\']', html)
    if m:
        return m.group(1)

    return None


def build_txt_url_with_pwd(txt_url, password):
    """如果 txt_url 本身不带 pwd，且文章有密码，尝试追加 pwd 参数。"""
    if not password:
        return txt_url
    parsed = urlparse(txt_url)
    qs = parse_qs(parsed.query)
    if any(k.lower() in ('pwd', 'password', 'key') for k in qs):
        return txt_url  # 已带密码参数
    sep = '&' if parsed.query else '?'
    return f"{txt_url}{sep}pwd={password}"


# ---------------- 主流程 ----------------

def main():
    # Step 1: 首页
    print(f"[1/4] 抓取首页: {BASE_URL}")
    home = fetch(BASE_URL)
    if not home:
        print("[main] 首页抓取失败，退出", file=sys.stderr)
        return
    soup = BeautifulSoup(home, 'html.parser')

    # Step 2: 找文章
    article_url, title = find_article_url(soup)
    if not article_url:
        print("[main] 未找到「免费精选节点」文章", file=sys.stderr)
        return
    article_url = urljoin(BASE_URL, article_url)
    print(f"[2/4] 找到文章: {title}")
    print(f"      URL: {article_url}")

    art = fetch(article_url, referer=BASE_URL)
    if not art:
        print("[main] 文章页抓取失败", file=sys.stderr)
        return
    soup = BeautifulSoup(art, 'html.parser')

    # Step 3: 密码 + txt 链接
    password = extract_password(soup, art)
    if password:
        print(f"[3/4] 文章密码: {password}")
    else:
        print("[3/4] 未提取到密码（可能不需要）")

    txt_url = find_txt_url(soup, art)
    if not txt_url:
        print("[main] 未找到 txt 链接", file=sys.stderr)
        return
    txt_url = urljoin(BASE_URL, txt_url)
    txt_url = build_txt_url_with_pwd(txt_url, password)
    print(f"      txt URL: {txt_url}")

    # Step 4: 下载 txt（带 Referer，防盗链）
    print(f"[4/4] 下载 txt...")
    content = fetch(txt_url, referer=article_url)
    if not content:
        print("[main] txt 下载失败", file=sys.stderr)
        return

    # 内容有效性检查
    if len(content.strip()) < 50:
        print(f"[main] txt 内容过短({len(content)}字符)，可能是错误页，内容前200字:\n{content[:200]}", file=sys.stderr)
        return

    # 文件名日期
    m = re.search(r'(\d{4})年(\d{1,2})月(\d{1,2})日', title)
    if m:
        date_str = f"{m.group(1)}{int(m.group(2)):02d}{int(m.group(3)):02d}"
    else:
        date_str = datetime.now().strftime("%Y%m%d")
    filename = f"nodes_{date_str}.txt"

    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(content)
    print(f"[完成] 已保存: {out_path} ({len(content)} 字符)")


if __name__ == "__main__":
    main()