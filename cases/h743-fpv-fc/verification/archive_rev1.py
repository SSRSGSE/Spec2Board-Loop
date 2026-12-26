from pathlib import Path
from hashlib import sha256
import pypdfium2 as pdfium
from PIL import Image

archive = Path(__file__).resolve().parent
out = archive.parents[1] / '02_Schematic_Outputs/Rev1'
src = archive / 'Native_Exports'
if not src.exists():
    staging = Path.home() / 'Documents/LCEDA-Pro/projects/H743_FPV_FC_V1'
    generated = ['Rev1_before.net','Rev1_QA.net','Rev1_QA.pdf','Rev1_checked.net','Rev1_checked.csv','H743_Rev1.net','H743_Rev1_BOM.csv','H743_Rev1_Review.pdf']
    assert all((staging/name).is_file() for name in generated)
    src.mkdir()
    for name in generated:
        (staging/name).rename(src/name)
for checked, name in [('Rev1_checked.net','H743_Rev1.net'), ('Rev1_checked.csv','H743_Rev1_BOM.csv'), ('H743_Rev1_Review.pdf','H743_Rev1_Review.pdf')]:
    data = (src/checked).read_bytes()
    assert data == (src/name).read_bytes(), name
    dest = out/name
    if not dest.exists():
        with dest.open('xb') as f:
            f.write(data)
    assert data == dest.read_bytes()
    print(name, len(data), sha256(data).hexdigest())
with pdfium.PdfDocument(out / 'H743_Rev1_Review.pdf') as doc:
    assert len(doc) == 5
    for i in range(len(doc)):
        page = doc[i]
        bitmap = page.render(scale=300/72)
        image = bitmap.to_pil()
        dest = out / f'H743_Rev1_P{i+1}_check.png'
        if not dest.exists():
            with dest.open('xb') as f:
                image.save(f, format='PNG', dpi=(300,300))
        with Image.open(dest) as rendered:
            assert rendered.size == image.size and rendered.width > 3400
            assert rendered.convert('RGB').tobytes()==image.convert('RGB').tobytes()
            print(dest.name, rendered.size, dest.stat().st_size)
        bitmap.close()
        page.close()
