"""keydiff12-ipad.html -> keydiff12-ipad.pdf (owner 12-14 00:32Z: the html did not render in Feishu).
Inlines kd12/*.jpg as data URIs, opens every <details>, A4 print CSS; weasyprint (pip) renders the MathJax SVG.
Run from lab/review:  <venv-with-weasyprint>/bin/python tools/kd12_pdf.py"""
import re, base64, weasyprint
h = open('keydiff12-ipad.html').read()
h = re.sub(r'src="(kd12/[^"]+)"', lambda m: 'src="data:image/jpeg;base64,' + base64.b64encode(open(m.group(1), 'rb').read()).decode() + '"', h)
h = h.replace(' loading="lazy"', '')
h = re.sub(r'<details(?![^>]*\bopen\b)', '<details open', h)
css = ('@page{size:A4;margin:14mm 12mm} body{max-width:none!important;background:#fff!important;'
       'font-family:"Microsoft YaHei UI","PingFang SC",sans-serif} img{max-width:100%!important;height:auto} h2,h3{break-after:avoid} nav{display:block}')
h = h.replace('</head>', '<style>' + css + '</style></head>', 1)
weasyprint.HTML(string=h, base_url='.').write_pdf('keydiff12-ipad.pdf')
