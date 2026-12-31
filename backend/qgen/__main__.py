import sys
from .sinh_cau_hoi import doc_file, in_ra, sinh_tai_lieu

kq, nhan = sinh_tai_lieu(doc_file(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 42)
print(nhan, "\n"); in_ra(kq)
