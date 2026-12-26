from pathlib import Path
import csv
import re
import sys
import tarfile

here = Path(__file__).resolve().parent
project = here.parents[1]
eda = Path.home() / 'Documents/LCEDA-Pro/projects/H743_FPV_FC_V1'
output = project / '02_Schematic_Outputs/Rev1'
stage = here / 'Native_Exports'
source = stage if '--stage' in sys.argv else output


def netlist(file):
    lines = iter(file.read_text(encoding='utf-8-sig').splitlines())
    assert next(lines).strip() == 'PROTEL NETLIST 2.0'
    parts, pins, networks = {}, {}, {}
    for token in lines:
        if token == '[':
            values = {}
            for key in lines:
                if key == ']':
                    break
                values[key] = next(lines).strip()
            ref = values['DESIGNATOR']
            assert ref not in parts and ref and '?' not in ref, ref
            parts[ref] = values
        elif token == '(':
            net = next(lines).strip()
            assert net and net not in networks, net
            networks[net] = []
            for line in lines:
                if line == ')':
                    break
                pin = line.split()[0]
                assert pin not in pins, pin
                pins[pin] = net
                networks[net].append(pin)
            assert len(networks[net]) > 1, net
    assert all(x.split('-')[0] in parts for x in pins)
    print(file.name, 'parts/nets/pins', len(parts), len(networks), len(pins), 'min endpoints', min(map(len, networks.values())))
    return parts, pins


base, old = netlist(output.parent / 'Latest/H743_Full.net')
pre, live = netlist(stage / 'Rev1_before.net')
assert live == old and set(pre) == set(base)
parts, pins = netlist(source / 'H743_Rev1.net')
removed = set('CE201 F201 D202 D203 R223 R215 R216 C225 C226 C227 C228'.split())
added = {f'C{i}' for i in range(235, 243)}
assert set(base) - set(parts) == removed and set(parts) - set(base) == added
expected = {p: ('VBAT_RAW' if net == 'VBAT_PROT' else net) for p,net in old.items() if p.split('-')[0] not in removed | {'U201','U202','U203'}}
for k in [59,60,61,62,67]:
    del expected[f'U1-{k}']
for i, net in {39:'M1',41:'M2',43:'M3',44:'M4',34:'LED_STRIP',1:'LED0_STATUS',2:'LED1_STATUS'}.items():
    expected[f'U1-{i}'] = net
expected['U3-9'] = 'GND'
for i, net in {1:'+5V_SYS',2:'GND',3:'+5V_SYS',5:'+3V3',6:'GND'}.items():
    expected[f'U203-{i}'] = net
for j, (v, rail) in enumerate([('5V','+5V_BEC'),('9V','+9V_VTX')]):
    u = f'U{201+j}'
    table = {1:'SW',2:'SW',3:'SW',4:'SW',5:'SW',6:'BOOT',8:'VCC',9:rail,10:'RT',11:'SS',12:'FB',18:'EN',20:'VBAT_RAW',21:'VBAT_RAW',22:'VBAT_RAW'}
    for i in range(1,32):
        if i != 16:
            name = table.get(i, 'GND')
            expected[f'{u}-{i}'] = f'{name}_{v}' if name in ['SW','BOOT','VCC','RT','SS','FB','EN'] else name
    expected[f'R{203+2*j}-2'] = f'FB_{v}'
    for num, a, b in [(235,f'VCC_{v}','GND'),(237,rail,'GND'),(239,f'SS_{v}','GND'),(241,rail,f'FB_{v}')]:
        expected[f'C{num+j}-1'] = a
        expected[f'C{num+j}-2'] = b
errors = [(p, expected.get(p), pins.get(p)) for p in sorted(set(pins) | set(expected)) if expected.get(p) != pins.get(p)]
assert not errors, errors
print('Pin delta check exact:',len(pins),'unchanged:',sum(old.get(p)==n for p,n in pins.items()))
reserved = [i for i in range(1,101) if f'U1-{i}' not in pins]
assert len(reserved)==37 and pins['U1-6']=='+3V3' and pins['U1-45']=='VTX_9V_EN'
print('U1 NC:',reserved)
assert [pins[f'J1-{i}'] for i in range(1,6)]==['+3V3','SWDIO','GND','SWCLK','NRST']
assert parts['J1']['FOOTPRINT']=='FC_SWD_5P_P1.27' and parts['J1']['Add into BOM']=='no'
assert parts['J4']['FOOTPRINT']=='CONN-SMD_8P-P1.00_SM08B-SRSS-TB' and parts['J4']['Manufacturer Part']=='SM08B-SRSS-TB(LF)(SN)'
assert all(p['Convert to PCB']=='yes' for p in parts.values())
ids = {'U3':'C190862','U7':'C353031','J4':'C160407','U201':'C470958','U202':'C470958','U203':'C22399950','L201':'C19191652','L202':'C19191652','R201':'C2766869','R202':'C2766869','R203':'C326758','R205':'C326758','R204':'C862992','R206':'C2075990'}
for num, code in [(219,'C105526'),(235,'C86018'),(237,'C15849'),(239,'C77571'),(241,'C94904')]:
    for i in (num,num+1):
        ids['C'+str(i)] = code
for i in [2,8,10,11,12,14,19,20,22,23,53,56,208,210,211,212,213,217,221,224]:
    ref = f'R{i}'
    ids[ref] = {212:'C11702',224:'C25741'}.get(i,'C25744')
    assert parts[ref]['FOOTPRINT']=='R0402' and parts[ref]['Value']==base[ref]['Value']
for ref, p in parts.items():
    if ref in ids:
        assert p['Supplier Part']==ids[ref], (ref,p.get('Supplier Part'))
    elif ref!='J1':
        for k in ['FOOTPRINT','Supplier Part','Manufacturer Part','Value']:
            assert p.get(k)==base[ref].get(k), (ref,k,p.get(k),base[ref].get(k))
    if ref!='J1':
        assert p['Add into BOM']==(base[ref]['Add into BOM'] if ref in base else 'yes'), ref
with (source/'H743_Rev1_BOM.csv').open(encoding='utf-16',newline='') as f:
    rows = list(csv.DictReader(f,delimiter='\t'))
bom = {}
for row in rows:
    refs = [x.strip() for x in row['Designator'].split(',')]
    assert len(refs)==int(row['Quantity']) and re.fullmatch('C[0-9]+',row['Supplier Part']), row
    for ref in refs:
        assert ref not in bom and ref in parts, ref
        for a,b in [('Supplier Part','Supplier Part'),('Manufacturer Part','Manufacturer Part'),('Footprint','FOOTPRINT')]:
            assert row[a]==parts[ref].get(b,''),(ref,a,row[a],parts[ref].get(b))
        bom[ref]=row['Supplier Part']
assert set(bom)=={ref for ref,p in parts.items() if p['Add into BOM']=='yes'}
assert 'R36' in bom and not {'R39','R42','R67','J1'} & set(bom)
print('BOM rows, assembled, excluded:',len(rows),len(bom),len(parts)-len(bom),'all quantities, MPN, footprints and C IDs match')
with tarfile.open(here/'pre_ECO.tar') as tar:
    for path in ['pcb/PCB1.epcb2','sch/Schematic1/Schematic1.ecfg']:
        same=tar.extractfile('H743_FPV_FC_V1/'+path).read()==(eda/path).read_bytes()
        print(path,'byte identical:',same)
        if path.startswith('pcb/'):
            assert same
