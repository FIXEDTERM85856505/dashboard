
```HTML
男生使用的时候：
<div class="profile-name">
  <span>Mr. 张三 / ZHANG San</span>

  <div class="single-gender male" aria-label="男性" title="男性">
    <svg viewBox="0 0 64 82" role="img" aria-hidden="true">
      <circle class="gender-symbol-shape" cx="32" cy="24" r="19"></circle>
      <path class="gender-symbol-shape" d="M32 43V69"></path>
      <path class="gender-symbol-shape" d="M19 60L32 74L45 60"></path>
    </svg>
  </div>
</div>
女生使用的时候：
<div class="profile-name">
  <span>Ms. 周艾丹 / ZHOU Aidan</span>

  <div class="single-gender female" aria-label="女性" title="女性">
    <svg viewBox="0 0 64 82" role="img" aria-hidden="true">
      <circle class="gender-symbol-shape" cx="32" cy="24" r="19"></circle>
      <path class="gender-symbol-shape" d="M32 43V76"></path>
      <path class="gender-symbol-shape" d="M18 61H46"></path>
    </svg>
  </div>
</div>


公共CSS文件：
:root {
  --male-symbol: #1296db;
  --female-symbol: #ed2471;
}

.single-gender {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 42px;
  flex: 0 0 auto;
}

.single-gender svg {
  display: block;
  width: 28px;
  height: 36px;
  overflow: visible;
}

/* 男生：蓝色 */
.single-gender.male {
  color: var(--male-symbol);
}

/* 女生：粉色 */
.single-gender.female {
  color: var(--female-symbol);
}

.gender-symbol-shape {
  fill: none;
  stroke: currentColor;
  stroke-width: 8;
  stroke-linecap: round;
  stroke-linejoin: round;
}
```

# BSCC Successor Planing Dashboard

# BSCC Successor Planing Dashboard
