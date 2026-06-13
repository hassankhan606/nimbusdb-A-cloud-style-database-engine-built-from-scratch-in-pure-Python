from setuptools import find_packages, setup

with open("README.md", encoding="utf-8") as f:
    long_description = f.read()

setup(
    name="nimbusdb",
    version="0.1.0",
    description="A from-scratch, educational cloud-style database engine in pure Python "
    "(LSM storage, B-Tree indexes, SQL subset, MVCC, Raft replication).",
    long_description=long_description,
    long_description_content_type="text/markdown",
    author="Your Name",
    license="MIT",
    packages=find_packages(exclude=["tests", "tests.*"]),
    python_requires=">=3.10",
    install_requires=[],
    extras_require={
        "dev": ["pytest>=7.4", "pytest-cov>=4.1", "black>=24.0", "flake8>=7.0", "mypy>=1.8"],
    },
    entry_points={
        "console_scripts": [
            "nimbusdb=nimbusdb.cli:main",
            "nimbusdb-server=nimbusdb.network.server:main",
        ],
    },
    classifiers=[
        "Development Status :: 3 - Alpha",
        "Intended Audience :: Developers",
        "Intended Audience :: Education",
        "Intended Audience :: Science/Research",
        "License :: OSI Approved :: MIT License",
        "Programming Language :: Python :: 3",
        "Topic :: Database :: Database Engines/Servers",
        "Topic :: Education",
    ],
)
