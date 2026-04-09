# MC_Edit_Tool
mayaでモーションキャプチャーの流し込みをした際に調整をしやすくなるスクリプトの開発
# Maya Mocap Adjustment Tool

Maya でモーションキャプチャーから作成したデータを調整する作業を、できるだけ分かりやすく、シンプルな UI で行うことを目的とした Python ツールです。

## Overview

このプロジェクトは、Maya 上でモーションキャプチャーデータを調整する際の作業負担を減らし、確認しやすく操作しやすいワークフローを目指して開発するツールです。

UI は 1 つにまとめ、できるだけシンプルな構成を前提としています。  
一方で、実際の調整作業で使いやすいことを重視し、必要な操作にアクセスしやすい設計を想定しています。

## Target Environment

- Autodesk Maya 2024
- Python

## Goals

- モーションキャプチャーデータの調整作業を効率化する
- 分かりやすくシンプルな単一 UI で操作できるようにする
- 調整作業時の操作性を重視する
- Maya 2024 を主対象として運用する

## Project Structure

```text
maya-mocap-adjustment-tool/
├─ README.md
├─ src/
│  └─ main.py
└─ ui/
   └─ main_window.py
