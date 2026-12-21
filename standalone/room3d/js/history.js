/**
 * 不可变状态快照历史栈（Command/Snapshot 模式）。
 * 确保 Ctrl+Z / Ctrl+Y 精确回滚坐标、旋转角与房间参数，避免增量逆操作漂移。
 */

function cloneState(obj) {
  if (typeof structuredClone === 'function') return structuredClone(obj);
  return JSON.parse(JSON.stringify(obj));
}

export class CommandHistory {
  constructor(maxEntries = 80) {
    this.maxEntries = maxEntries;
    this.stack = [];
    this.index = -1;
  }

  /** 清空并设置初始快照 */
  reset(state, label = '初始状态') {
    this.stack = [{ state: cloneState(state), label }];
    this.index = 0;
  }

  /** 提交一次新快照（自动截断 redo 分支） */
  commit(state, label = '编辑') {
    if (this.index < this.stack.length - 1) {
      this.stack = this.stack.slice(0, this.index + 1);
    }
    this.stack.push({ state: cloneState(state), label });
    if (this.stack.length > this.maxEntries) {
      this.stack.shift();
    } else {
      this.index += 1;
    }
    this.index = this.stack.length - 1;
  }

  canUndo() {
    return this.index > 0;
  }

  canRedo() {
    return this.index >= 0 && this.index < this.stack.length - 1;
  }

  undo() {
    if (!this.canUndo()) return null;
    this.index -= 1;
    return cloneState(this.stack[this.index].state);
  }

  redo() {
    if (!this.canRedo()) return null;
    this.index += 1;
    return cloneState(this.stack[this.index].state);
  }

  peekLabel() {
    if (this.index < 0 || this.index >= this.stack.length) return '';
    return this.stack[this.index].label || '';
  }

  peekUndoLabel() {
    return this.canUndo() ? (this.stack[this.index].label || '') : '';
  }

  peekRedoLabel() {
    return this.canRedo() ? (this.stack[this.index + 1].label || '') : '';
  }

  size() {
    return this.stack.length;
  }
}
