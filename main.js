import { mountOptics } from "./optics.js";

const questions = [
  ["A、B、C 依次入栈，谁先出栈？", ["A 元素","B 元素","C 元素","无法确定"], 2, "栈遵循后进先出原则。最后压入的 C 在栈顶。", "第一章 · 栈与队列"],
  ["普通队列中，最早入队的元素会怎样？", ["最先出队","最后出队","随机出队","留在队尾"], 0, "元素从队尾进入、从队首离开，因此队列遵循先进先出原则。", "第一章 · 栈与队列"],
  ["在有序数组中，二分查找的最坏时间复杂度是？", ["O(1)","O(log n)","O(n)","O(n²)"], 1, "每次比较后可排除约一半的候选区间，查找次数随数组长度呈对数增长。", "第二章 · 查找"],
  ["怎样遍历键值互异的二叉搜索树，可得到递增序列？", ["前序遍历","层序遍历","后序遍历","中序遍历"], 3, "中序遍历先左子树、再根节点、最后右子树，正好从小到大访问键值。", "第三章 · 树与图"],
  ["在无权图中，从起点寻找边数最少的路径，适合用哪种搜索？", ["深度优先","广度优先","二分查找","顺序查找"], 1, "广度优先搜索按距离逐层访问，首次到达目标时经过的边数最少。", "第三章 · 树与图"]
];
const $ = s => document.querySelector(s);
const quiz = $("#quiz");
let deck, index, missed;
function action(text, run) {
  const button = document.createElement("button");
  button.className = "primary";
  button.textContent = text;
  button.onclick = run;
  quiz.append(button);
}
function start(items = questions, focus = true) {
  deck = items;
  index = 0;
  missed = [];
  render(focus);
}
function render(focus) {
  const [prompt, options, answer, why, source] = deck[index];
  $("#count").textContent = [index + 1, deck.length].map(n => String(n).padStart(2,"0")).join(" / ");
  $("#track div").style.width = 100 * (index + 1) / deck.length + "%";
  quiz.innerHTML = '<h3 tabindex="-1"></h3><div class="choices"></div><div class="feedback" role="status">选一个答案，立即查看解析。<br>仅使用示例题，本页不上传课件。</div>';
  $("#quiz h3").textContent = prompt;
  options.forEach((option, i) => {
    const choice = document.createElement("button");
    choice.innerHTML = "<b>" + "ABCD"[i] + "</b>" + option;
    choice.onclick = () => {
      const buttons = document.querySelectorAll(".choices button");
      buttons.forEach(b => b.disabled = true);
      buttons[answer].className = "right";
      if (i !== answer) {
        missed.push(deck[index]);
        choice.className = "wrong";
      }
      $(".feedback").innerHTML = "<strong>" + (i === answer ? "答对了！" : "正确答案为 " + "ABCD"[answer] + "。") + "</strong>" + why + "<small>依据　" + source + "</small>";
      action(index + 1 === deck.length ? "查看成绩 →" : "下一题 →", () => {
        if (++index < deck.length) render(true);
        else {
          quiz.innerHTML = '<h3 tabindex="-1">答对 ' + (deck.length - missed.length) + " / " + deck.length + " 题</h3><p>" +
            (missed.length ? "建议回看 " + [...new Set(missed.map(q => q[4]))].join("、") : "本轮全对！试试用自己的课件练习。") + "</p><br>";
          if (missed.length) action("重练错题", () => start(missed));
          action("再做五题", () => start());
          $("#quiz h3").focus();
        }
      });
      $("#quiz .primary").focus({preventScroll:true});
    };
    $(".choices").append(choice);
  });
  if (focus) $("#quiz h3").focus();
}
start(questions, false);
document.querySelectorAll("#steps button").forEach(btn => {
  btn.onclick = () => {
    $("#steps [aria-pressed=true]").setAttribute("aria-pressed","false");
    btn.setAttribute("aria-pressed","true");
    $("#shot").src = btn.dataset.img + ".webp";
    $("#shot").alt = btn.dataset.alt;
  };
});
if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
  document.addEventListener("pointermove", e => {
    const glass = e.target.closest(".lens");
    if (!glass || e.pointerType === "touch") return;
    const rect = glass.getBoundingClientRect();
    glass.style.setProperty("--x", e.clientX - rect.left + "px");
    glass.style.setProperty("--y", e.clientY - rect.top + "px");
  });
  if (window.ResizeObserver) mountOptics();
}
