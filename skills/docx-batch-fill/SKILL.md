# Word 模板批量生成器

> 读 Excel → 填 docx 模板 → 批量输出 docx

## 脚本

```
generate_witness_records.py
```

## 用法

```powershell
python generate_witness_records.py -e data.xlsx -t template.docx -o result.docx
python generate_witness_records.py --dump-mapping config.json
```

## 适用场景

施工见证记录、检测报告、合同、任何 docx 表格模板 + Excel 数据源
