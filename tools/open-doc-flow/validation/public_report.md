# Public validation report

- tool version: 0.1.0
- total: 34, passed: 34, failed: 0
- duration: 62348 ms

| Case | Category | Expect | Status | Pages | Repairs | Warnings | Pass |
|---|---|---|---|---:|---:|---:|---|
| poi_60316.docx | word | success | success | 1 | 0 | 0 | PASS |
| py_docx_test.docx | word | success | success | 1 | 0 | 0 | PASS |
| py_docx_having_images.docx | word | success | success | 1 | 0 | 0 | PASS |
| poi_55966.docx | word | success | success | 1 | 0 | 0 | PASS |
| poi_52288.docx | word | success | success | 1 | 0 | 0 | PASS |
| poi_123233_charts.xlsx | excel | success | degraded | 2 | 0 | 1 | PASS |
| poi_1_NoIden.xlsx | excel | success | success | 2 | 0 | 0 | PASS |
| poi_50755_formula.xlsx | excel | success | success | 1 | 1 | 0 | PASS |
| poi_47504.xlsx | excel | success | success | 1 | 0 | 0 | PASS |
| poi_Simple.xls | excel_legacy | success | success | 1 | 0 | 0 | PASS |
| poi_chinese-provinces.xls | excel_legacy | success | success | 1 | 0 | 0 | PASS |
| poi_SampleShow.pptx | slides | success | success | 2 | 0 | 0 | PASS |
| py_pptx_test.pptx | slides | success | success | 1 | 0 | 0 | PASS |
| poi_basic_test_ppt_file.ppt | slides_legacy | success | success | 2 | 0 | 0 | PASS |
| poi_54880_chinese.ppt | slides_legacy | success | success | 1 | 0 | 0 | PASS |
| lo_DUMMY2.odt | odf_text | success | success | 5 | 0 | 0 | PASS |
| lo_WordTest_edit.odt | odf_text | success | success | 1 | 0 | 0 | PASS |
| poi_SampleSS.ods | odf_sheet | success | success | 2 | 0 | 0 | PASS |
| lo_3AnchorTypes.ods | odf_sheet | success | success | 1 | 0 | 0 | PASS |
| lo_AllTransitions.odp | odf_slides | success | success | 76 | 0 | 0 | PASS |
| lo_4010_min.rtf | rtf | success | success | 1 | 0 | 0 | PASS |
| lo_PageAndParagraphFilled.html | html | success | success | 1 | 0 | 0 | PASS |
| lo_inlined_image.html | html | success | success | 1 | 0 | 0 | PASS |
| poi_README.md | markdown | success | success | 3 | 0 | 0 | PASS |
| seaborn_iris.csv | csv | success | success | 7 | 0 | 0 | PASS |
| exif_Landscape_6.jpg | image | success | success | 1 | 0 | 0 | PASS |
| exif_Portrait_6.jpg | image | success | success | 1 | 0 | 0 | PASS |
| py_docx_300-dpi.TIF | image | success | success | 1 | 0 | 0 | PASS |
| py_docx_72-dpi.tiff | image | success | success | 1 | 0 | 0 | PASS |
| enc_PasswordProtected.doc | encrypted | encrypted | failed | 0 | 0 | 0 | PASS |
| enc_protected_passtika.xlsx | encrypted | encrypted | failed | 0 | 0 | 0 | PASS |
| enc_password.xls | encrypted | encrypted | failed | 0 | 0 | 0 | PASS |
| enc_Password_Protected-hello.ppt | encrypted | encrypted | failed | 0 | 0 | 0 | PASS |
| corrupt_xlsx-corrupted.xlsx | corrupt | recoverable | failed | 0 | 0 | 1 | PASS |

## Source URLs

- `poi_60316.docx` (word): https://raw.githubusercontent.com/apache/poi/trunk/test-data/document/60316.docx  
  sha256=`0bfd17f6ccbf1d410278fcd9141c6007b521ebb0cba53276eddb52bdd16c4769`, bytes=48142
- `py_docx_test.docx` (word): https://raw.githubusercontent.com/python-openxml/python-docx/master/tests/test_files/test.docx  
  sha256=`fba1c76b66ff30982e5281941ca1111eaeaeb092abb6dfbe1730bed3774f40b6`, bytes=31773
- `py_docx_having_images.docx` (word): https://raw.githubusercontent.com/python-openxml/python-docx/master/tests/test_files/having-images.docx  
  sha256=`72f40baa1b89e4849e817121dbbf148ed78e51be9bf04d8e6f4bc1494aa517b7`, bytes=132875
- `poi_55966.docx` (word): https://raw.githubusercontent.com/apache/poi/trunk/test-data/document/55966.docx  
  sha256=`4409a5e95d229c5ab94fb24aac1a53ee47d0d66c9e75b7f39d80f10c218abedb`, bytes=20757
- `poi_52288.docx` (word): https://raw.githubusercontent.com/apache/poi/trunk/test-data/document/52288.docx  
  sha256=`8ab0f0afddd11ab43bd2dcfe4e5b51f8a4dfcc948fe3f327b338bcc2c3733bee`, bytes=12788
- `poi_123233_charts.xlsx` (excel): https://raw.githubusercontent.com/apache/poi/trunk/test-data/spreadsheet/123233_charts.xlsx  
  sha256=`47e9e8dea87494d17dbacce9aa3a9ec31cb2b26b288de05ca95c0a4622ca7f80`, bytes=12957
- `poi_1_NoIden.xlsx` (excel): https://raw.githubusercontent.com/apache/poi/trunk/test-data/spreadsheet/1_NoIden.xlsx  
  sha256=`87c8aa12cc031a54be9e2a3b1d6aec37b095eaafbb874218ad829528f13d286e`, bytes=8038
- `poi_50755_formula.xlsx` (excel): https://raw.githubusercontent.com/apache/poi/trunk/test-data/spreadsheet/50755_workday_formula_example.xlsx  
  sha256=`c519f7c90b74d2c92500c47370a6b85a0a19430a0ee6470254fcbeaaa71fc505`, bytes=7928
- `poi_47504.xlsx` (excel): https://raw.githubusercontent.com/apache/poi/trunk/test-data/spreadsheet/47504.xlsx  
  sha256=`37e7a84e23ba6df5d7a160d760101f309e1580f79e37d461b211177c83e6fd4f`, bytes=30048
- `poi_Simple.xls` (excel_legacy): https://raw.githubusercontent.com/apache/poi/trunk/test-data/spreadsheet/Simple.xls  
  sha256=`2b5ec8298bacffdca61c50f6f7607da0a4e63cf76fa011c62f203e6a66bc072a`, bytes=13824
- `poi_chinese-provinces.xls` (excel_legacy): https://raw.githubusercontent.com/apache/poi/trunk/test-data/spreadsheet/chinese-provinces.xls  
  sha256=`0c4f1a10e9586ecda6b64a1f435ff8d8cd0a57d7e430e2f264a0d44e4c66d711`, bytes=4096
- `poi_SampleShow.pptx` (slides): https://raw.githubusercontent.com/apache/poi/trunk/test-data/slideshow/SampleShow.pptx  
  sha256=`bfb4b2f07c9233afd2f32aa5781d849d0c7d225bf03721a10becf487b481d828`, bytes=39083
- `py_pptx_test.pptx` (slides): https://raw.githubusercontent.com/scanny/python-pptx/master/tests/test_files/test.pptx  
  sha256=`8765677cdf43181ef41657cedf28485b5f2cbf166667218c217af07f8336c96f`, bytes=37859
- `poi_basic_test_ppt_file.ppt` (slides_legacy): https://raw.githubusercontent.com/apache/poi/trunk/test-data/slideshow/basic_test_ppt_file.ppt  
  sha256=`e8fd4c38ad72ce3735acbca0b60dd5870fb60f819c169e3947d166f4f1bcc79d`, bytes=15360
- `poi_54880_chinese.ppt` (slides_legacy): https://raw.githubusercontent.com/apache/poi/trunk/test-data/slideshow/54880_chinese.ppt  
  sha256=`c6a7769355bd678958fcd74eada9cd556a2d863014729e69b270e8679b6f484d`, bytes=103936
- `lo_DUMMY2.odt` (odf_text): https://raw.githubusercontent.com/LibreOffice/core/master/sw/qa/extras/odfexport/data/DUMMY2.odt  
  sha256=`d258b8a94e066b967cb2b44193628cb8ad8a48ab60323c4c371f4ffad7d76938`, bytes=11086
- `lo_WordTest_edit.odt` (odf_text): https://raw.githubusercontent.com/LibreOffice/core/master/sw/qa/extras/odfexport/data/WordTest_edit.odt  
  sha256=`a4dbdaa3c751d177a298ba2d0b9dac290c57104c115a6cef42a4c701d36be3e0`, bytes=6496
- `poi_SampleSS.ods` (odf_sheet): https://raw.githubusercontent.com/apache/poi/trunk/test-data/spreadsheet/SampleSS.ods  
  sha256=`a551ef35d3faddae4bf135960bde419f4a0140f9398c2218614b089ae8a4b46f`, bytes=20391
- `lo_3AnchorTypes.ods` (odf_sheet): https://raw.githubusercontent.com/LibreOffice/core/master/sc/qa/unit/data/ods/3AnchorTypes.ods  
  sha256=`41d2fba49ec54dcda69d606e255969a074559fe38e99d122708b1639b8fcf677`, bytes=79920
- `lo_AllTransitions.odp` (odf_slides): https://raw.githubusercontent.com/LibreOffice/core/master/sd/qa/unit/data/AllTransitions.odp  
  sha256=`ac1bde0f64550eacc78a9c47eeefc09aee618edb687f3ecfb9f1ae8ad02af7a3`, bytes=15719
- `lo_4010_min.rtf` (rtf): https://raw.githubusercontent.com/LibreOffice/core/master/sw/qa/extras/rtfexport/data/4010_min.rtf  
  sha256=`82c6c8c7805bb9508fa51229cbb33c6d5bae591a666ea10be3a7449a2a5c2db6`, bytes=13787
- `lo_PageAndParagraphFilled.html` (html): https://raw.githubusercontent.com/LibreOffice/core/master/sw/qa/extras/htmlimport/data/PageAndParagraphFilled.html  
  sha256=`9ca8bd33cac82dc487d14261fefa6637e16bb8758b1b87a0d4abd56cbb976448`, bytes=9501
- `lo_inlined_image.html` (html): https://raw.githubusercontent.com/LibreOffice/core/master/sw/qa/extras/htmlimport/data/inlined_image.html  
  sha256=`f82fdaa0d0119826ca6d40fd8af052a19ade4175a7b89be744c0f9b0e2483ff0`, bytes=28194
- `poi_README.md` (markdown): https://raw.githubusercontent.com/apache/poi/trunk/README.md  
  sha256=`2e1372fee02cd66eab689bde8a8ecefdf362b9f3712b00375735df2f685729ad`, bytes=4623
- `seaborn_iris.csv` (csv): https://raw.githubusercontent.com/mwaskom/seaborn-data/master/iris.csv  
  sha256=`9cc1c345c71bcc9b486b74cbf6063fa66f4bb5e0f603a4b3c3471ec2e5e8e355`, bytes=3858
- `exif_Landscape_6.jpg` (image): https://raw.githubusercontent.com/recurser/exif-orientation-examples/master/Landscape_6.jpg  
  sha256=`9b344e9f0c869d8637ea22e672df9451d8d3cc1d2d0b291af3b284e538e5f124`, bytes=352727
- `exif_Portrait_6.jpg` (image): https://raw.githubusercontent.com/recurser/exif-orientation-examples/master/Portrait_6.jpg  
  sha256=`eb1f8c59199fc7d27361cb1bb9b82cb91f77cc0bd2934be516bcebb2e2eb9d33`, bytes=251800
- `py_docx_300-dpi.TIF` (image): https://raw.githubusercontent.com/python-openxml/python-docx/master/tests/test_files/300-dpi.TIF  
  sha256=`678b4af53f87daa1d589377f3d18d5819ccf5846213e6fe1bad23d8919a281c6`, bytes=125824
- `py_docx_72-dpi.tiff` (image): https://raw.githubusercontent.com/python-openxml/python-docx/master/tests/test_files/72-dpi.tiff  
  sha256=`2ba7a2669a6ec0ecde6f4aa283a2786467e244fa69f80a31e6d21d666bf520d3`, bytes=9454
- `enc_PasswordProtected.doc` (encrypted): https://raw.githubusercontent.com/apache/poi/trunk/test-data/document/PasswordProtected.doc  
  sha256=`863d2216a6f5bb4cec0ea4131a05ae0822dbce347e2940155ef638c6d64935fe`, bytes=19968
- `enc_protected_passtika.xlsx` (encrypted): https://raw.githubusercontent.com/apache/poi/trunk/test-data/spreadsheet/protected_passtika.xlsx  
  sha256=`e58713895915de62efead6d99018245cc5490cddd2493c84508b4a67fb001581`, bytes=12800
- `enc_password.xls` (encrypted): https://raw.githubusercontent.com/apache/poi/trunk/test-data/spreadsheet/password.xls  
  sha256=`3ad12a829132d9c157d213c623af9c534b1449c42e93ab39b17ca53c909ac412`, bytes=22528
- `enc_Password_Protected-hello.ppt` (encrypted): https://raw.githubusercontent.com/apache/poi/trunk/test-data/slideshow/Password_Protected-hello.ppt  
  sha256=`8d0dd9f53317a720687cf5234af0c021fab665194b09b9bb56a3f71b495bf45a`, bytes=10752
- `corrupt_xlsx-corrupted.xlsx` (corrupt): https://raw.githubusercontent.com/apache/poi/trunk/test-data/spreadsheet/xlsx-corrupted.xlsx  
  sha256=`56f6e3105f5123f8cebb35ea722a54fb101e16e1e1146097e61dce59d561c50c`, bytes=6842

> Samples are third-party public test data downloaded only for validation;
> binaries are not redistributed in this repository.
