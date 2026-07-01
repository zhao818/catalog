import openpyxl
import os

path = r"D:\山西建投建筑有限公司\资料文件\永德县水利进度实时更新（报销已规范）.xlsx"
if not os.path.exists(path):
    print(f"FILE NOT FOUND at {path}")
else:
    wb = openpyxl.load_workbook(path, data_only=False)
    print(f"Sheets: {wb.sheetnames}")
    
    ws = None
    for s in wb.sheetnames:
        if "材料" in s or "提交" in s:
            ws = wb[s]
            print(f"Using sheet: {s}")
            break
    if ws is None:
        ws = wb.active
        print(f"Using active sheet: {ws.title}")
    
    # Check K9
    ck9 = ws['K9']
    print(f"\n--- K9 value={repr(ck9.value)} data_type={ck9.data_type}")
    
    # Check K9 as formula view
    wb2 = openpyxl.load_workbook(path, data_only=True)
    ws2 = wb2[ws.title]
    ck9v = ws2['K9']
    print(f"K9 (calculated) = {repr(ck9v.value)}")
    
    # B93:B178 samples
    print("\n--- B93:B178 ---")
    for r in range(93, min(179, 93+20)):
        c = ws[f'B{r}']
        print(f"  B{r}: {repr(c.value)} (type={c.data_type})")
    
    # D93:D178 samples
    print("\n--- D93:D178 ---")
    for r in range(93, min(179, 93+20)):
        c = ws[f'D{r}']
        print(f"  D{r}: {repr(c.value)} (type={c.data_type})")
    
    # Find the formula
    print("\n--- All SUMIF formulas ---")
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row, min_col=1, max_col=ws.max_column):
        for cell in row:
            if cell.value and isinstance(cell.value, str) and 'SUMIF' in str(cell.value).upper():
                print(f"  {cell.coordinate}: {cell.value}")
    
    # Also check what the total sum of D93:D178 is
    total_d = 0
    for r in range(93, 179):
        v = ws2[f'D{r}'].value
        if isinstance(v, (int, float)):
            total_d += v
    print(f"\n--- Total D93:D178 (calculated) = {total_d} ---")
    
    # Check what matches K9
    k9_val = ck9v.value
    print(f"\n--- Matching K9={repr(k9_val)} in B93:B178 ---")
    match_count = 0
    match_sum = 0
    for r in range(93, 179):
        bv = ws2[f'B{r}'].value
        dv = ws2[f'D{r}'].value
        if bv == k9_val:
            match_count += 1
            match_sum += (dv if isinstance(dv, (int, float)) else 0)
            print(f"  B{r}={repr(bv)}  D{r}={repr(dv)}  MATCH")
    print(f"  Total matches: {match_count}, Sum of D: {match_sum}")
    
    # Check for empty/blank cells in B93:B178
    blank_count = sum(1 for r in range(93, 179) if ws2[f'B{r}'].value is None)
    print(f"\n--- Blank cells in B93:B178: {blank_count} ---")
    if blank_count > 0:
        blank_d_sum = 0
        for r in range(93, 179):
            if ws2[f'B{r}'].value is None:
                dv = ws2[f'D{r}'].value
                blank_d_sum += (dv if isinstance(dv, (int, float)) else 0)
        print(f"  Sum of D for blank B cells: {blank_d_sum}")
    
    # Check if K9 is empty
    print(f"\n--- K9 empty? {k9_val is None or k9_val == ''} ---")
    
    wb.close()
    wb2.close()
