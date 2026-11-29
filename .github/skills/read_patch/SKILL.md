---
name: read_patch
description: Use this skill create comprehensive code reading docs
---

### Understand codebase

####  code base history cache in memory

modify below command line follow the user filter instructions by
conditions like:
    - folder
    - time
    - commit range
    - author
    - regexp

```bash
    git log --all --format=fuller > .github/REPL/fix.archive/repo_memory/commit.history.txt
```

#### dig into diffs

read  .github/REPL/fix.archive/repo_memory/commit.history.txt carefuly use 'git format-patch' to generate essential commit patch and save them in the folder  .github/REPL/fix.archive/repo_memory

#### summary  design and architecture

- address user questions about the design big picture

- save as 
  .github/REPL/fix.archive/design/architecture.md

- should include essential code snippet, and links to patch or source
  code as citation
  
- draw essential design concept in ASCII graph and table

- server as the most important reference for implement and refractory work

