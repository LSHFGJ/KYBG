set positional-arguments

default:
    @just --list

bootstrap:
    bun install --frozen-lockfile
    bun tools/toolchain/install.ts

doctor:
    bun tools/dev/tasks.ts doctor

fmt:
    bun tools/dev/tasks.ts fmt

check:
    bun tools/dev/tasks.ts check

contracts:
    bun tools/dev/tasks.ts contracts

build:
    bun tools/dev/tasks.ts build

test:
    bun tools/dev/tasks.ts test

verify:
    bun tools/dev/tasks.ts verify

fixture output:
    bun tools/fixture/generate.ts "$1"
