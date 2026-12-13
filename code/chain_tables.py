"""Conservative candidates from pdftotext -layout annual and interim reports.

Call extract_tables on a complete document, with its PDF form feeds intact.
Only unbroken names with explicit sales/purchase direction are eligible.
The caller verifies the issuer, publication date and PDF hash before merging.
"""
import re

_AMOUNT = r'(?:\d{1,3}(?:,\d{3})+|\d+)\.\d\d'
_RANK = re.compile(
    rf'^\s*([1-5])\s+(.{{3,65}}?)\s+({_AMOUNT})\s+(\d{{1,3}}(?:\.\d+)?)\s*[%％]\s*(?:是|否)?\s*$')
_BUY = ('采购商品','采购货物','接受劳务','材料采购','采购材料','采购原材料','采购原料','采购设备',
        '采购产品','购买产品','购买商品','商品采购','原材料采购','产品采购','采购服务','接受服务',
        '采购商品、接受劳务','采购商品及接受劳务','采购商品和接受劳务','购买商品、接受劳务')
_SELL = ('销售商品','销售产品','销售货物','出售商品','提供劳务','产品销售','商品销售','销售材料',
         '销售原材料','提供服务','销售商品及提供劳务','出售商品、提供劳务','销售商品、提供劳务',
         '销售商品和提供劳务','技术服务收入','销售设备','销售服务')
_TRADE = re.compile(r'^\s*(.{5,55}?(?:公司|研究院|研究所|有限合伙）|有限合伙\)))\s+('+
                    '|'.join(_BUY+_SELL)+rf')\s+(?:市场价\s+)?({_AMOUNT})(?:\s+|$)')
_END = re.compile(r'(?:公司|集团|研究院|研究所|大学|有限合伙[）)]|\b(?:GmbH|Ltd|Limited|Corp|Inc)\.?)$',re.I)
_ANON = re.compile(r'客户|供应商|第[一二三四五\d]|某|匿名|保密|第.名|单位[一二三四五A-E]|[×*]|[Xx]{2}|合计|关联方|公司[一二三四五A-E]|本公司|同一控制|及其|其他|其它')

def compact(text):
    return ''.join(text.split())

def named(name):
    return (not re.match(r'^(?:[A-Z0-9 -]+公司|[^a-zA-Z]{0,1}股份有限公司)$',name)
            and len(compact(name))>=5 and _END.search(name) and not _ANON.search(name)
            and not re.search(r'[、,，/；;：:0-9]|^[（(]|^.{0,1}(?:股份|有限责任|有限)公司',name.strip())
            and not re.match(r'^.{0,2}股份有限公司$',name.strip())
            and name.count('公司')<=1 and not name.startswith(('有限公司','股份有限','集团有限','子公司'))
            and name.count('(')+name.count('（')==name.count(')')+name.count('）'))

def extract_tables(text):
    """Yield page, purchasing flag, counterparty, product, excerpt and basis."""
    rank = role = None
    for page, raw in enumerate(text.split('\f'),1):
        for line in raw.splitlines():
            if not line.strip():
                continue
            short = compact(line)
            if '序号' in short and len(short)<95:
                if '客户' in short and '销售' in short:
                    rank=(False,page,0)
                elif '供应商' in short and '采购' in short:
                    rank=(True,page,0)
                else:
                    rank=None
            if rank:
                buy,start,age=rank
                rank=(buy,start,age+1) if age<14 and page-start<=1 and '合计' not in short else None
                m=_RANK.fullmatch(line) if rank else None
                if m:
                    pos,name,amt,pct=m.groups()
                    if named(name.strip()) and float(amt.replace(',',''))>0 and 0<float(pct)<=100:
                        yield (page,buy,name,('前五供应商' if buy else '前五客户')+' · 第'+pos+'名',
                               line.strip(),'rank')
            if '关联交易内容' in short or ('关联方' in short and '交易内容' in short):
                role=(page,0)
            if not role:
                continue
            start,age=role
            if age>75 or page>start+1 or re.search('关联租赁|关联担保|关联方应收|关键管理人员',short):
                role=None
                continue
            role=(start,age+1)
            m=_TRADE.match(line)
            if m:
                name,product,amt=m.groups()
                if not named(name.strip()) or float(amt.replace(',',''))<=0:
                    continue
                if len(line[m.end(2):m.start(3)])>22 and len(re.findall(_AMOUNT,line))<2:
                    continue
                # Never substitute a budget/approved limit for an observed transaction.
                if re.search(r'[是否]',line) and len(re.findall(_AMOUNT,line.split('否')[0].split('是')[0]))<2:
                    continue
                yield (page,product in _BUY,name,'关联'+product,line.strip(),'related')
