package com.liteerp.framework.exception;

import com.liteerp.common.api.Result;
import com.liteerp.common.exception.BizException;
import com.liteerp.common.exception.ErrorCode;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.ConstraintViolationException;
import lombok.extern.slf4j.Slf4j;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.security.access.AccessDeniedException;
import org.springframework.security.core.AuthenticationException;
import org.springframework.validation.FieldError;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.HttpRequestMethodNotSupportedException;
import org.springframework.web.servlet.resource.NoResourceFoundException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;
import org.springframework.web.multipart.MultipartException;
import org.springframework.web.multipart.support.MissingServletRequestPartException;

import java.time.format.DateTimeParseException;
import java.util.stream.Collectors;

/**
 * 全局异常处理。
 * 原则：业务异常原样透出（前端可直接展示），系统异常只回笼统提示，详细堆栈只进日志。
 */
@Slf4j
@RestControllerAdvice
public class GlobalExceptionHandler {

    @ExceptionHandler(BizException.class)
    public Result<Void> handleBiz(BizException e, HttpServletRequest request) {
        log.warn("业务异常 uri={} code={} msg={}", request.getRequestURI(), e.getCode(), e.getMessage());
        return Result.fail(e.getCode(), e.getMessage());
    }

    @ExceptionHandler(MethodArgumentNotValidException.class)
    public Result<Void> handleValid(MethodArgumentNotValidException e) {
        String msg = e.getBindingResult().getFieldErrors().stream()
                .map(FieldError::getDefaultMessage)
                .collect(Collectors.joining("；"));
        return Result.fail(ErrorCode.PARAM_ERROR.getCode(), msg);
    }

    @ExceptionHandler(ConstraintViolationException.class)
    public Result<Void> handleConstraint(ConstraintViolationException e) {
        return Result.fail(ErrorCode.PARAM_ERROR.getCode(), e.getMessage());
    }

    @ExceptionHandler(HttpMessageNotReadableException.class)
    public Result<Void> handleUnreadable(HttpMessageNotReadableException e) {
        return Result.fail(ErrorCode.PARAM_ERROR.getCode(), "请求体格式不正确");
    }

    /**
     * 参数格式错不该被当成系统故障。
     *
     * <p>报表与对账单等接口直接用 {@code LocalDate.parse} 吃用户输入的日期，
     * 格式错会抛 {@link DateTimeParseException}；路径/查询参数类型不匹配（如把 id 传成字母）
     * 抛 {@link MethodArgumentTypeMismatchException}。这两类都是调用方问题，
     * 必须回 400 级别的明确提示，而不是落到兜底分支变成「系统繁忙」。</p>
     */
    @ExceptionHandler({DateTimeParseException.class, MethodArgumentTypeMismatchException.class})
    public Result<Void> handleBadParam(Exception e, HttpServletRequest request) {
        log.warn("参数格式错误 uri={} msg={}", request.getRequestURI(), e.getMessage());
        return Result.fail(ErrorCode.PARAM_ERROR.getCode(), "参数格式不正确，日期请用 yyyy-MM-dd");
    }

    @ExceptionHandler(DuplicateKeyException.class)
    public Result<Void> handleDuplicate(DuplicateKeyException e) {
        log.warn("唯一键冲突: {}", e.getMessage());
        return Result.fail(ErrorCode.MASTER_DATA_DUPLICATE.getCode(), "编码已存在，请更换后重试");
    }

    /**
     * 安全异常必须继续抛给 Spring Security 的异常转换链，否则 401/403 会被吞成 500。
     */
    @ExceptionHandler({AccessDeniedException.class, AuthenticationException.class})
    public void handleSecurity(RuntimeException e) {
        throw e;
    }

    /**
     * 路径存在但方法不支持（如对只读列表 POST）要回 405，而不是「系统繁忙」。
     */
    @ExceptionHandler({MultipartException.class, MissingServletRequestPartException.class})
    public Result<Void> handleMultipart(Exception e, HttpServletRequest request) {
        log.warn("上传请求格式不正确 uri={} msg={}", request.getRequestURI(), e.getMessage());
        return Result.fail(ErrorCode.PARAM_ERROR.getCode(), "请用 multipart/form-data 上传文件，字段名 file");
    }

    @ExceptionHandler({HttpRequestMethodNotSupportedException.class, NoResourceFoundException.class})
    public Result<Void> handleMethod(Exception e, HttpServletRequest request) {
        log.warn("请求方法或路径不匹配 uri={} msg={}", request.getRequestURI(), e.getMessage());
        return Result.fail(ErrorCode.METHOD_NOT_ALLOWED.getCode(), "接口不支持该请求方式");
    }

    @ExceptionHandler(Exception.class)
    public Result<Void> handleUnknown(Exception e, HttpServletRequest request) {
        log.error("未捕获异常 uri={}", request.getRequestURI(), e);
        return Result.fail(ErrorCode.SYSTEM_ERROR.getCode(), ErrorCode.SYSTEM_ERROR.getMessage());
    }
}