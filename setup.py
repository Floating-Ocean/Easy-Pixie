"""
pip包信息
"""

from pathlib import Path

import setuptools

FONT_DIR = "data/na1co-sans"
FONT_FILES = [f"{FONT_DIR}/ttf/Na1coSans-{style}.ttf"
              for style in ("Light", "Regular", "Medium", "Bold", "Black")]
FONT_FILES.append(f"{FONT_DIR}/OFL.txt")
for resource in FONT_FILES:
    if not (Path(__file__).parent / "easy_pixie" / resource).is_file():
        raise FileNotFoundError(
            f"缺少 {resource}，请先在源码仓库运行 git submodule update --init --recursive"
        )


with open("README.md", "r", encoding='utf-8') as fh:
    long_description = fh.read()

setuptools.setup(name="Easy-Pixie",
                 version="0.0.12",
                 author="Floating Ocean",
                 author_email="sea113290980@gmail.com",
                 description="A tool to simplify the use of python graphic library pixie-python.",
                 long_description=long_description,
                 long_description_content_type="text/markdown",
                 url="https://github.com/Floating-Ocean",
                 classifiers=[
                     "Programming Language :: Python :: 3",
                     "License :: OSI Approved :: MIT License",
                     "Operating System :: OS Independent",
                 ],
                 python_requires='>=3.10.0',
                 packages=["easy_pixie"],
                 install_requires=['pixie-python>=4.3.0'],
                 package_data={"easy_pixie": ["data/color/*.json", *FONT_FILES]},
                 include_package_data=False)
